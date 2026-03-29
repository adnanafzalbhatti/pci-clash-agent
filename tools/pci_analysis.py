# tools/pci_analysis.py

import os
import re
import json
import pandas as pd
import folium
from math import radians, cos, sin, asin, sqrt, degrees, atan2

# ── Session state ──────────────────────────────────────────────────────────────
SESSION = {
    "sectors_df":         None,
    "conflicts_col":      [],
    "conflicts_conf":     [],
    "collision_adjacency":{},
    "confusion_adjacency":{},
    "neighbor_nodes":     {},
    "neighbor_cells":     {},
    "suggestions":        [],
    "post_fix_conflicts": [],
}

DATA_DIR   = "data"
OUTPUT_DIR = "outputs"

BEAMWIDTH          = 65.0
SECTOR_RADIUS_KM   = 0.15
MICRO_RADIUS_PX    = 4
WEDGE_ANCHOR_FACTOR= 0.6
MAP_CENTER         = [0.0, 0.0]   # overridden at runtime by the first sector's coordinates


# ── Helpers ────────────────────────────────────────────────────────────────────

def calculate_bearing(lat1, lon1, lat2, lon2):
    dLon = radians(lon2 - lon1)
    lat1, lat2 = radians(lat1), radians(lat2)
    y = sin(dLon) * cos(lat2)
    x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dLon)
    return (degrees(atan2(y, x)) + 360) % 360

def get_destination_point(lat, lon, azimuth, distance_km):
    if azimuth is None or pd.isna(azimuth): return lat, lon
    R = 6371.0
    lat_rad, lon_rad, az_rad = radians(lat), radians(lon), radians(azimuth)
    dist_ratio = distance_km / R
    new_lat = asin(sin(lat_rad) * cos(dist_ratio) + cos(lat_rad) * sin(dist_ratio) * cos(az_rad))
    new_lon = lon_rad + atan2(sin(az_rad) * sin(dist_ratio) * cos(lat_rad),
                              cos(dist_ratio) - sin(lat_rad) * sin(new_lat))
    return degrees(new_lat), degrees(new_lon)

def get_wedge_points(lat, lon, azimuth, radius_km, beamwidth):
    if azimuth is None or pd.isna(azimuth): return None
    points = [[lat, lon]]
    for angle in range(int(azimuth - beamwidth/2), int(azimuth + beamwidth/2) + 1, 5):
        pt = get_destination_point(lat, lon, angle, radius_km)
        points.append([pt[0], pt[1]])
    points.append([lat, lon])
    return points

def get_core_node(s):
    m = re.search(r'\d+', str(s))
    return m.group(0) if m else str(s).strip()

def clean_id(s):
    return re.sub(r'[^a-zA-Z0-9]', '_', str(s))

def clean_and_map_columns(df):
    df.columns = [str(c).strip() for c in df.columns]
    mappings = {
        'CellID':   r'(?i)^(cell\s*id|cellid|ci|cell_id|cell)$',
        'Latitude': r'(?i)^(lat|latitude|y)$',
        'Longitude':r'(?i)^(lon|long|longitude|x)$',
        'PCI':      r'(?i)^(nrpci|pci|phy\s*cell\s*id)$',
        'EARFCN':   r'(?i)^(earfcndl|ssbfrequency|earfcn|dl_earfcn|freq|frequency|arfcn)$',
        'Azimuth':  r'(?i)^(azimuth|bearing|azi)$',
        'Vendor':   r'(?i)^(vendor|manufacturer|mfg|oem|make|brand|ran_vendor)$',
        'Market':   r'(?i)^(market|mkt|region|area)$',
    }
    if 'nRPCI' in df.columns:
        df.rename(columns={'nRPCI': 'PCI'}, inplace=True)
    for standard, pattern in mappings.items():
        if standard in df.columns: continue
        for col in df.columns:
            if re.match(pattern, col):
                df.rename(columns={col: standard}, inplace=True)
                break
    return df

def get_smart_site_id(cell_id):
    s = str(cell_id)
    parts = s.split('_')
    raw_site = parts[0]
    match = re.match(r"([A-Za-z]+)(\d+)", raw_site)
    if match: return f"{match.group(1)}-{match.group(2)[-4:]}"
    return raw_site

def get_sector_identifier(cell_id):
    parts = str(cell_id).split('_')
    for i, part in enumerate(parts):
        if part.isdigit() and i > 0:
            sector_block = parts[i-1]
            letters = [c for c in sector_block if c.isalpha()]
            if letters: return letters[-1].upper()
    if len(parts) > 1:
        letters = [c for c in parts[1] if c.isalpha()]
        if letters: return letters[-1].upper()
    return "UNK"

def haversine_km(lat1, lon1, lat2, lon2):
    return 2 * asin(sqrt(
        sin((radians(lat2)-radians(lat1))/2)**2 +
        cos(radians(lat1)) * cos(radians(lat2)) *
        sin((radians(lon2)-radians(lon1))/2)**2
    )) * 6371


# ── Tool 1: analyze_lte_pci ────────────────────────────────────────────────────

def analyze_lte_pci(network_file: str, relations_file: str, enbid_file: str = None) -> dict:
    try:
        net_path = os.path.join(DATA_DIR, network_file)
        rel_path = os.path.join(DATA_DIR, relations_file)

        df = pd.read_csv(net_path, encoding='utf-8-sig')
        df = clean_and_map_columns(df)

        for col, default in [('Azimuth', 0), ('Vendor', 'Unknown'), ('Market', 'Unknown')]:
            if col not in df.columns: df[col] = default
        df['Vendor'] = df['Vendor'].fillna('Unknown')
        df['Market'] = df['Market'].fillna('Unknown')

        df['RawNodeID']  = df['CellID'].apply(lambda x: str(x).split('_')[0])
        df['SectorKey']  = [f"{get_smart_site_id(c)}_{get_sector_identifier(c)}" for c in df['CellID']]
        df['Is_Omni']    = ['Q' in str(c) for c in df['CellID']]
        df['SmartSiteID']= df['CellID'].apply(get_smart_site_id)

        sectors_df = df.groupby(['SectorKey', 'EARFCN']).agg({
            'SmartSiteID': 'first', 'RawNodeID': 'first',
            'Latitude': 'first', 'Longitude': 'first',
            'PCI': 'first', 'Azimuth': 'first',
            'Vendor': 'first', 'Market': 'first',
            'Is_Omni': 'first', 'CellID': lambda x: list(x)
        }).reset_index()

        anchor_lats, anchor_lons = [], []
        for _, row in sectors_df.iterrows():
            if row['Is_Omni']:
                anchor_lats.append(row['Latitude']); anchor_lons.append(row['Longitude'])
            else:
                alat, alon = get_destination_point(row['Latitude'], row['Longitude'],
                                                   row['Azimuth'], SECTOR_RADIUS_KM * WEDGE_ANCHOR_FACTOR)
                anchor_lats.append(alat); anchor_lons.append(alon)
        sectors_df['Anchor_Lat'] = anchor_lats
        sectors_df['Anchor_Lon'] = anchor_lons
        sectors_df = sectors_df.sort_values('Latitude').reset_index(drop=True)

        cell_to_sector = {str(c).strip(): r.to_dict()
                          for _, r in sectors_df.iterrows() for c in r['CellID']}

        rel_df = pd.read_csv(rel_path)
        enb_to_node = {}
        if enbid_file:
            enb_path = os.path.join(DATA_DIR, enbid_file)
            try:
                enb_df = pd.read_csv(enb_path)
                enb_to_node = {str(r['eNBId']).strip(): get_core_node(r['NodeId'])
                               for _, r in enb_df.iterrows()}
            except Exception:
                pass

        neighbor_nodes, neighbor_cells = {}, {}
        for _, row in rel_df.iterrows():
            src = str(row['EUtranCellFDDId']).strip()
            if not src or src == 'nan': continue
            if src not in neighbor_nodes:
                neighbor_nodes[src] = set(); neighbor_cells[src] = set()
            tgt_cell = str(row.get('Target_Cell', 'nan')).strip()
            if tgt_cell not in ('nan', 'None'):
                neighbor_cells[src].add(tgt_cell)
                neighbor_nodes[src].add(get_core_node(tgt_cell.split('_')[0]))
                continue
            tgt_rel = str(row.get('EUtranCellRelationId', 'nan')).strip()
            if tgt_rel == 'nan': continue
            if tgt_rel.startswith('310410-'):
                parts = tgt_rel.split('-')
                if len(parts) >= 2 and enb_to_node.get(parts[1]):
                    neighbor_nodes[src].add(enb_to_node[parts[1]])
            else:
                neighbor_cells[src].add(tgt_rel)
                neighbor_nodes[src].add(get_core_node(tgt_rel.split('_')[0]))

        conflicts_col, conflicts_conf = [], []
        col_adj = {clean_id(r['SectorKey']): [] for r in sectors_df.to_dict('records')}
        conf_adj= {clean_id(r['SectorKey']): [] for r in sectors_df.to_dict('records')}
        rows = sectors_df.to_dict('records')

        for i in range(len(rows)):
            s1 = rows[i]
            for j in range(i + 1, len(rows)):
                s2 = rows[j]
                if abs(s1['Latitude'] - s2['Latitude']) > 0.1: break
                if abs(s1['Longitude'] - s2['Longitude']) > 0.1: continue
                if s1['EARFCN'] != s2['EARFCN'] or s1['PCI'] != s2['PCI']: continue

                is_neighbor = False
                n2_core = get_core_node(s2['RawNodeID'])
                n1_core = get_core_node(s1['RawNodeID'])
                for c1 in s1['CellID']:
                    if n2_core in neighbor_nodes.get(c1, set()) or \
                       any(c2 in neighbor_cells.get(c1, set()) for c2 in s2['CellID']):
                        is_neighbor = True; break
                if not is_neighbor:
                    for c2 in s2['CellID']:
                        if n1_core in neighbor_nodes.get(c2, set()) or \
                           any(c1 in neighbor_cells.get(c2, set()) for c1 in s1['CellID']):
                            is_neighbor = True; break
                if not is_neighbor: continue

                dist = haversine_km(s1['Latitude'], s1['Longitude'], s2['Latitude'], s2['Longitude'])
                sid1, sid2 = clean_id(s1['SectorKey']), clean_id(s2['SectorKey'])
                col_adj[sid1].append(sid2); col_adj[sid2].append(sid1)
                conflicts_col.append({
                    'Issue': 'Collision (Relation)', 'Value': s1['PCI'], 'EARFCN': s1['EARFCN'],
                    'Distance_KM': round(dist, 3),
                    'Source_Cells': ', '.join(s1['CellID']), 'Target_Cells': ', '.join(s2['CellID']),
                    'Confused_With': 'N/A',
                    'Source_Vendor': s1['Vendor'], 'Target_Vendor': s2['Vendor'],
                    'Source_Key': s1['SectorKey'], 'Target_Key': s2['SectorKey'],
                    'S_Lat': s1['Anchor_Lat'], 'S_Lon': s1['Anchor_Lon'],
                    'T_Lat': s2['Anchor_Lat'], 'T_Lon': s2['Anchor_Lon'],
                })

        rel_clean = rel_df.dropna(subset=['Target_Cell', 'PCI'])
        for src_id, group in rel_clean.groupby('EUtranCellFDDId'):
            src_id = str(src_id).strip()
            if src_id not in cell_to_sector: continue
            src_info = cell_to_sector[src_id]
            for (earfcn, pci), sub in group.groupby(['EUtranFreqRelationId', 'PCI']):
                valid = [str(t).strip() for t in sub['Target_Cell'].dropna().unique()
                         if str(t).strip() in cell_to_sector]
                if len(valid) <= 1: continue
                sites = {}
                for t in valid:
                    sk = cell_to_sector[t]['SmartSiteID']
                    sites.setdefault(sk, []).append(t)
                if len(sites) <= 1: continue
                for t in valid:
                    tgt = cell_to_sector[t]
                    confused_with = [x for x in valid if cell_to_sector[x]['SmartSiteID'] != tgt['SmartSiteID']]
                    if not confused_with: continue
                    dist = haversine_km(src_info['Latitude'], src_info['Longitude'],
                                        tgt['Latitude'], tgt['Longitude'])
                    sid1, sid2 = clean_id(src_info['SectorKey']), clean_id(tgt['SectorKey'])
                    conf_adj[sid1].append(sid2); conf_adj[sid2].append(sid1)
                    conflicts_conf.append({
                        'Issue': 'PCI Confusion', 'Value': pci, 'EARFCN': earfcn,
                        'Distance_KM': round(dist, 3),
                        'Source_Cells': src_id, 'Target_Cells': t,
                        'Confused_With': ', '.join(confused_with),
                        'Source_Vendor': src_info['Vendor'], 'Target_Vendor': tgt['Vendor'],
                        'Source_Key': src_info['SectorKey'], 'Target_Key': tgt['SectorKey'],
                        'S_Lat': src_info['Anchor_Lat'], 'S_Lon': src_info['Anchor_Lon'],
                        'T_Lat': tgt['Anchor_Lat'], 'T_Lon': tgt['Anchor_Lon'],
                    })

        SESSION['sectors_df']          = sectors_df
        SESSION['conflicts_col']        = conflicts_col
        SESSION['conflicts_conf']       = conflicts_conf
        SESSION['collision_adjacency']  = col_adj
        SESSION['confusion_adjacency']  = conf_adj
        SESSION['neighbor_nodes']       = neighbor_nodes
        SESSION['neighbor_cells']       = neighbor_cells

        example_cols = [
            f"  • {c['Source_Key']} ↔ {c['Target_Key']} | PCI {c['Value']} | {c['Distance_KM']} km"
            for c in conflicts_col[:5]
        ]
        example_conf = [
            f"  • {c['Source_Key']} → {c['Target_Key']} | PCI {c['Value']}"
            for c in conflicts_conf[:5]
        ]

        return {
            "status": "success",
            "collision_count": len(conflicts_col),
            "confusion_count": len(conflicts_conf),
            "total_sectors_analyzed": len(sectors_df),
            "collision_examples": example_cols,
            "confusion_examples": example_conf,
            "next_steps": "You can now call generate_map or export_excel_report."
        }

    except Exception as e:
        return {"status": "error", "message": str(e)}


# ── Tool 2: generate_map ───────────────────────────────────────────────────────

def generate_map(map_type: str, output_filename: str) -> dict:
    sectors_df = SESSION.get('sectors_df')
    if sectors_df is None:
        return {"status": "error", "message": "No analysis data found. Run analyze_lte_pci first."}

    conflicts = SESSION['conflicts_col'] if map_type == 'Collision' else SESSION['conflicts_conf']
    adjacency = SESSION['collision_adjacency'] if map_type == 'Collision' else SESSION['confusion_adjacency']
    out_path  = os.path.join(OUTPUT_DIR, output_filename)

    _create_interactive_map(sectors_df, conflicts, adjacency, out_path, map_type)
    return {"status": "success", "map_saved_to": out_path, "conflicts_shown": len(conflicts)}


def _create_interactive_map(sectors_df, conflicts, collision_adjacency, output_file, map_type='Collision'):
    if not sectors_df.empty:
        m = folium.Map(
            location=[sectors_df.iloc[0]['Latitude'], sectors_df.iloc[0]['Longitude']],
            zoom_start=14, tiles='CartoDB positron', zoom_snap=0.25, zoom_delta=0.25
        )
    else:
        m = folium.Map(location=MAP_CENTER, zoom_start=12, tiles='CartoDB positron',
                       zoom_snap=0.25, zoom_delta=0.25)

    search_data = {}
    fg_lines   = folium.FeatureGroup(name=f"{map_type}s")
    fg_sectors = folium.FeatureGroup(name="Sectors")

    for c in conflicts:
        pts = [[c['S_Lat'], c['S_Lon']], [c['T_Lat'], c['T_Lon']]]
        src_id, tgt_id = clean_id(c['Source_Key']), clean_id(c['Target_Key'])
        line_classes = f"issue_line {src_id} {tgt_id}"
        if map_type == 'Confusion':
            label = f"CONFUSION: {c['Source_Key']} -> {c['Target_Key']} | PCI:{c['Value']}"
            folium.PolyLine(pts, color='orange', weight=2, opacity=0.8, tooltip=label, class_name=line_classes).add_to(fg_lines)
        else:
            label = f"COLLISION: {c['Source_Key']} <-> {c['Target_Key']} | PCI:{c['Value']}"
            folium.PolyLine(pts, color='red', weight=2, opacity=0.8, tooltip=label, class_name=line_classes).add_to(fg_lines)

    for i, row in sectors_df.iterrows():
        vendor  = str(row['Vendor']).lower().strip()
        v_color = 'blue' if 'eric' in vendor else 'green' if 'nok' in vendor else 'gray'
        sec_id  = clean_id(row['SectorKey'])
        for raw_cell in row['CellID']:
            search_data[raw_cell] = {'lat': row['Latitude'], 'lon': row['Longitude'], 'id': sec_id}
        search_data[row['SectorKey']] = {'lat': row['Latitude'], 'lon': row['Longitude'], 'id': sec_id}
        popup_txt = (f"<b>{row['SectorKey']}</b><br>{row['Vendor']}<br>{row['Market']}<br>"
                     f"Az: {row['Azimuth']}<br><small>Cells: {', '.join(row['CellID'])}</small>")
        kwargs = {'color': v_color, 'fill': True,
                  'fill_opacity': 0.6 if not row['Is_Omni'] else 1.0,
                  'popup': popup_txt, 'class_name': f"sector_element {sec_id}"}
        if row['Is_Omni']:
            folium.CircleMarker([row['Latitude'], row['Longitude']], radius=MICRO_RADIUS_PX, **kwargs).add_to(fg_sectors)
        else:
            wedge = get_wedge_points(row['Latitude'], row['Longitude'], row['Azimuth'], SECTOR_RADIUS_KM, BEAMWIDTH)
            folium.Polygon(locations=wedge, weight=1, **kwargs).add_to(fg_sectors)

    fg_sectors.add_to(m)
    fg_lines.add_to(m)

    search_json = json.dumps(search_data)
    adj_json    = json.dumps(collision_adjacency)

    js_script = f"""
    <script>
    var searchIndex = {search_json};
    var collisionMap = {adj_json};
    document.addEventListener('DOMContentLoaded', function() {{
        var activeElements = [];
        var searchContainer = document.createElement('div');
        searchContainer.innerHTML = `
            <div style="position: fixed; top: 10px; right: 50px; z-index: 9999; background: white; padding: 10px; border: 2px solid grey; border-radius: 5px;">
                <label style="font-weight:bold; display:block; margin-bottom:5px;">Enter CellName (Ctrl+F)</label>
                <input type="text" id="cellSearchBox" placeholder="Type cell ID..." style="width: 200px; padding: 5px;">
                <div id="searchResult" style="color: red; font-size: 12px; margin-top: 5px;"></div>
            </div>`;
        document.body.appendChild(searchContainer);
        var searchBox = document.getElementById('cellSearchBox');
        function resetMap() {{
            $('.issue_line').css({{'display': 'block', 'stroke-opacity': 0.7, 'stroke-width': 2}});
            activeElements.forEach(secID => {{
                $('.' + secID).css({{'stroke': '', 'fill': '', 'fill-opacity': '', 'opacity': ''}});
            }});
            activeElements = [];
        }}
        function highlightRed(secID) {{
            var el = $('.' + secID);
            if (el.length === 0) return;
            el.css({{'stroke': 'red', 'fill': 'red', 'fill-opacity': 1.0, 'opacity': 1.0}});
            activeElements.push(secID);
        }}
        function focusOnSector(targetID) {{
            resetMap();
            $('.issue_line').css('display', 'none');
            var connectedLines = $('.issue_line.' + targetID);
            connectedLines.css({{'display': 'block', 'stroke-opacity': 1.0, 'stroke-width': 5}});
            highlightRed(targetID);
            (collisionMap[targetID] || []).forEach(highlightRed);
        }}
        searchBox.addEventListener('keydown', function(e) {{
            if (e.key === 'Enter') {{
                var target = searchIndex[this.value.trim()];
                if (target) {{
                    focusOnSector(target.id);
                    document.getElementById('searchResult').innerText = "Found!";
                    document.getElementById('searchResult').style.color = "green";
                    for(var key in window) if (window[key] instanceof L.Map) window[key].flyTo([target.lat, target.lon], 16);
                }} else {{
                    document.getElementById('searchResult').innerText = "Cell not found";
                    document.getElementById('searchResult').style.color = "red";
                }}
            }}
        }});
        $('body').on('click', function(e) {{
            if ($(e.target).closest('.leaflet-control-container, .leaflet-popup-pane, #cellSearchBox').length) return;
            if ($(e.target).closest('path.sector_element').length) {{
                var classes = $(e.target).attr('class').split(/\\s+/);
                var clickedID = classes.find(c => c.match(/^[a-zA-Z0-9]+_[a-zA-Z0-9]+$/));
                if (clickedID) {{ focusOnSector(clickedID); e.stopPropagation(); return; }}
            }}
            resetMap();
        }});
        document.addEventListener('keydown', e => {{ if ((e.ctrlKey || e.metaKey) && e.key === 'f') {{ e.preventDefault(); searchBox.focus(); }} }});
        setTimeout(resetMap, 500);
    }});
    </script>
    <style>path.leaflet-interactive {{ stroke-linejoin: round; }}</style>
    """
    m.get_root().html.add_child(folium.Element(js_script))

    if map_type == 'Confusion':
        legend_line = '<span style="color:orange; font-weight:bold">Orange Line:</span> Confusion<br>'
    else:
        legend_line = '<span style="color:red; font-weight:bold">Red Line:</span> Collision<br>'

    legend_html = f'''
     <div style="position: fixed; bottom: 50px; left: 50px; width: 230px; height: auto;
     border:2px solid grey; z-index:9999; font-size:14px; background-color:white; opacity:0.9; padding: 10px; box-sizing: border-box;">
     <b style="white-space: nowrap;">Legend: {map_type} Map</b><br>
     <i style="background:blue; width:10px; height:10px; display:inline-block; margin-top:5px;"></i> Ericsson<br>
     <i style="background:green; width:10px; height:10px; display:inline-block; margin-top:5px;"></i> Nokia<br>
     <hr style="margin: 8px 0;">
     {legend_line}
     <span style="background:red; width:10px; height:10px; display:inline-block; margin-top:5px;"></span> Active Target<br>
     <hr style="margin: 8px 0;">
     <small><i>Click Sector/Line to Focus.<br>Click Map to Reset.</i></small></div>'''

    m.get_root().html.add_child(folium.Element(legend_html))
    folium.LayerControl().add_to(m)
    m.save(output_file)
    print(f"Map saved: {output_file}")


# ── Tool 3: export_excel_report ────────────────────────────────────────────────

def export_excel_report(output_filename: str) -> dict:
    all_conflicts = SESSION['conflicts_col'] + SESSION['conflicts_conf']
    if not all_conflicts:
        return {"status": "error", "message": "No conflicts to export. Run analyze_lte_pci first."}
    out_path = os.path.join(OUTPUT_DIR, output_filename)
    cols = ['Issue', 'EARFCN', 'Value', 'Distance_KM',
            'Source_Cells', 'Target_Cells', 'Confused_With',
            'Source_Vendor', 'Target_Vendor']
    pd.DataFrame(all_conflicts)[cols].to_excel(out_path, index=False)
    return {"status": "success", "report_saved_to": out_path, "rows_exported": len(all_conflicts)}


# ── Tool 4: summarize_by_vendor ────────────────────────────────────────────────

def summarize_by_vendor() -> dict:
    all_conflicts = SESSION['conflicts_col'] + SESSION['conflicts_conf']
    if not all_conflicts:
        return {"status": "error", "message": "No conflicts to summarize. Run analyze_lte_pci first."}
    from collections import defaultdict
    vendor_pairs = defaultdict(int)
    for c in all_conflicts:
        pair = tuple(sorted([c['Source_Vendor'], c['Target_Vendor']]))
        vendor_pairs[pair] += 1
    return {
        "status": "success",
        "by_vendor_pair": {f"{a} ↔ {b}": count for (a, b), count in vendor_pairs.items()}
    }


# ── Tool 5: suggest_pci_fixes ──────────────────────────────────────────────────
#
# ALGORITHM
# ---------
# Step 1 — Build neighbor PCI map
#   For every sector, collect PCIs of all neighbors on the same EARFCN.
#   These are "forbidden" — assigning any of them would create a new collision.
#
# Step 2 — Rank colliding sectors by collision count
#   Fix the worst offender in each pair first to minimise total changes.
#
# Step 3 — Find a clean PCI using max-spread strategy
#   Build full list of clean candidates (0-503, not forbidden, not current).
#   Apply LTE mod-3 filter: prefer PCIs with different mod-3 than all neighbors
#   (avoids PSS sequence reuse between neighboring sectors).
#   From the filtered list, pick the candidate FURTHEST from all currently
#   used PCIs on that EARFCN — spreads suggestions across the full 0-503 range
#   instead of clustering at 0, 1, 2.
#
# Step 4 — Apply to a working copy and re-run collision detection
#   Original SESSION data is never modified — kept intact for reference.
#
# Step 5 — Return full before/after report
# ─────────────────────────────────────────────────────────────────────────────

def suggest_pci_fixes(max_fixes: int = None) -> dict:

    sectors_df     = SESSION.get('sectors_df')
    conflicts_col  = SESSION.get('conflicts_col', [])
    neighbor_nodes = SESSION.get('neighbor_nodes', {})
    neighbor_cells = SESSION.get('neighbor_cells', {})

    if sectors_df is None:
        return {"status": "error", "message": "No analysis data. Run analyze_lte_pci first."}
    if not conflicts_col:
        return {"status": "success", "message": "No PCI collisions found — nothing to fix!",
                "suggestions": [], "verification": {"collisions_before": 0, "collisions_after": 0}}

    # ── Step 1: Build neighbor PCI map
    cell_to_row = {}
    for _, row in sectors_df.iterrows():
        for cell in row['CellID']:
            cell_to_row[str(cell).strip()] = row

    sector_neighbor_pcis = {}
    for _, row in sectors_df.iterrows():
        key     = (row['SectorKey'], row['EARFCN'])
        forbidden = set()
        for cell in row['CellID']:
            cell_str = str(cell).strip()
            for nbr_cell in neighbor_cells.get(cell_str, set()):
                nbr_str = str(nbr_cell).strip()
                if nbr_str in cell_to_row:
                    nbr_row = cell_to_row[nbr_str]
                    if nbr_row['EARFCN'] == row['EARFCN']:
                        forbidden.add(nbr_row['PCI'])
        sector_neighbor_pcis[key] = forbidden

    for c in conflicts_col:
        k1 = (c['Source_Key'], c['EARFCN'])
        k2 = (c['Target_Key'], c['EARFCN'])
        if k1 not in sector_neighbor_pcis: sector_neighbor_pcis[k1] = set()
        if k2 not in sector_neighbor_pcis: sector_neighbor_pcis[k2] = set()
        sector_neighbor_pcis[k1].add(c['Value'])
        sector_neighbor_pcis[k2].add(c['Value'])

    # ── Step 2: Rank and select sectors to fix
    collision_count = {}
    for c in conflicts_col:
        collision_count[c['Source_Key']] = collision_count.get(c['Source_Key'], 0) + 1
        collision_count[c['Target_Key']] = collision_count.get(c['Target_Key'], 0) + 1

    sectors_to_fix = set()
    for c in conflicts_col:
        src_count = collision_count.get(c['Source_Key'], 0)
        tgt_count = collision_count.get(c['Target_Key'], 0)
        fix_target = c['Source_Key'] if src_count >= tgt_count else c['Target_Key']
        sectors_to_fix.add((fix_target, c['EARFCN']))

    sectors_to_fix = list(sectors_to_fix)
    if max_fixes:
        sectors_to_fix.sort(key=lambda x: collision_count.get(x[0], 0), reverse=True)
        sectors_to_fix = sectors_to_fix[:max_fixes]

    # ── Step 3: Find clean PCI using max-spread + mod-3 strategy
    suggestions   = []
    reserved_pcis = {}

    for (sector_key, earfcn) in sectors_to_fix:
        key      = (sector_key, earfcn)
        forbidden = sector_neighbor_pcis.get(key, set()).copy()

        for (other_key, other_earfcn), other_pci in reserved_pcis.items():
            if other_earfcn == earfcn:
                src_cells = sectors_df[sectors_df['SectorKey'] == sector_key]['CellID']
                tgt_cells = sectors_df[sectors_df['SectorKey'] == other_key]['CellID']
                if not src_cells.empty and not tgt_cells.empty:
                    src_list = src_cells.values[0]
                    tgt_list = tgt_cells.values[0]
                    for sc in src_list:
                        if any(tc in neighbor_cells.get(str(sc).strip(), set())
                               for tc in [str(t) for t in tgt_list]):
                            forbidden.add(other_pci)
                            break

        matching = sectors_df[sectors_df['SectorKey'] == sector_key]
        if matching.empty:
            continue
        current_pci = int(matching.iloc[0]['PCI'])

        clean_candidates = [
            p for p in range(504)
            if p not in forbidden and p != current_pci
        ]
        if not clean_candidates:
            continue

        neighbor_mod3s  = {int(p) % 3 for p in forbidden}
        mod3_preferred  = [p for p in clean_candidates if p % 3 not in neighbor_mod3s]
        if mod3_preferred:
            clean_candidates = mod3_preferred

        used_pcis = set(
            int(row['PCI'])
            for _, row in sectors_df.iterrows()
            if row['EARFCN'] == earfcn
        )
        used_pcis.update(reserved_pcis.values())

        def min_distance(candidate):
            if not used_pcis:
                return candidate
            return min(abs(candidate - u) for u in used_pcis)

        new_pci = max(clean_candidates, key=min_distance)

        reserved_pcis[key] = new_pci
        suggestions.append({
            'sector':          sector_key,
            'earfcn':          earfcn,
            'old_pci':         current_pci,
            'new_pci':         new_pci,
            'forbidden_count': len(forbidden),
            'collision_count': collision_count.get(sector_key, 0)
        })

    if not suggestions:
        return {"status": "error", "message": "Could not find clean PCIs. All candidates were forbidden."}

    # ── Step 4: Apply to working copy and re-run collision detection
    modified_df = sectors_df.copy()
    for s in suggestions:
        mask = (modified_df['SectorKey'] == s['sector']) & (modified_df['EARFCN'] == s['earfcn'])
        modified_df.loc[mask, 'PCI'] = s['new_pci']

    new_conflicts = []
    rows = modified_df.sort_values('Latitude').to_dict('records')
    for i in range(len(rows)):
        s1 = rows[i]
        for j in range(i + 1, len(rows)):
            s2 = rows[j]
            if abs(s1['Latitude'] - s2['Latitude']) > 0.1: break
            if abs(s1['Longitude'] - s2['Longitude']) > 0.1: continue
            if s1['EARFCN'] != s2['EARFCN'] or s1['PCI'] != s2['PCI']: continue
            is_neighbor = False
            n2_core = get_core_node(s2['RawNodeID'])
            n1_core = get_core_node(s1['RawNodeID'])
            for c1 in s1['CellID']:
                if n2_core in neighbor_nodes.get(c1, set()) or \
                   any(c2 in neighbor_cells.get(c1, set()) for c2 in s2['CellID']):
                    is_neighbor = True; break
            if not is_neighbor:
                for c2 in s2['CellID']:
                    if n1_core in neighbor_nodes.get(c2, set()) or \
                       any(c1 in neighbor_cells.get(c2, set()) for c1 in s1['CellID']):
                        is_neighbor = True; break
            if not is_neighbor: continue
            dist = haversine_km(s1['Latitude'], s1['Longitude'], s2['Latitude'], s2['Longitude'])
            new_conflicts.append({
                'Source_Key': s1['SectorKey'], 'Target_Key': s2['SectorKey'],
                'PCI': s1['PCI'], 'EARFCN': s1['EARFCN'], 'Distance_KM': round(dist, 3)
            })

    # ── Step 5: Build report
    collisions_before = len(conflicts_col)
    collisions_after  = len(new_conflicts)

    original_pairs  = {(min(c['Source_Key'], c['Target_Key']),
                        max(c['Source_Key'], c['Target_Key'])) for c in conflicts_col}
    remaining_pairs = {(min(c['Source_Key'], c['Target_Key']),
                        max(c['Source_Key'], c['Target_Key'])) for c in new_conflicts}
    resolved_pairs  = original_pairs - remaining_pairs
    new_pairs       = remaining_pairs - original_pairs

    suggestion_lines = [
        f"  • {s['sector']} | EARFCN {s['earfcn']} | "
        f"PCI {s['old_pci']} → {s['new_pci']} "
        f"(was in {s['collision_count']} collision(s))"
        for s in suggestions
    ]
    new_collision_lines = [
        f"  ⚠ {c['Source_Key']} ↔ {c['Target_Key']} | PCI {c['PCI']}"
        for c in new_conflicts
        if (min(c['Source_Key'], c['Target_Key']),
            max(c['Source_Key'], c['Target_Key'])) in new_pairs
    ]

    SESSION['suggestions']        = suggestions
    SESSION['post_fix_conflicts'] = new_conflicts

    return {
        "status": "success",
        "summary": {
            "collisions_before":          collisions_before,
            "collisions_after":           collisions_after,
            "collisions_resolved":        len(resolved_pairs),
            "new_collisions_introduced":  len(new_pairs),
            "sectors_fixed":              len(suggestions),
        },
        "suggestions": suggestion_lines,
        "verification": {
            "result": "CLEAN — no new collisions introduced" if len(new_pairs) == 0
                      else f"WARNING — {len(new_pairs)} new collision(s) introduced",
            "remaining_collisions": collisions_after,
            "new_collisions": new_collision_lines if new_collision_lines else ["None"]
        },
        "note": (
            "These are recommended changes only. Apply them in your NMS/SON tool. "
            "Re-run a full drive test or SON audit after applying changes in production."
        )
    }


# ── Tool 6: export_pci_suggestions ────────────────────────────────────────────

def export_pci_suggestions(output_filename: str) -> dict:
    suggestions = SESSION.get('suggestions', [])
    post_fix    = SESSION.get('post_fix_conflicts', [])

    if not suggestions:
        return {"status": "error", "message": "No suggestions found. Run suggest_pci_fixes first."}

    out_path = os.path.join(OUTPUT_DIR, output_filename)

    suggestions_rows = [{
        'Sector':              s['sector'],
        'EARFCN':              s['earfcn'],
        'Current_PCI':         s['old_pci'],
        'Suggested_PCI':       s['new_pci'],
        'Collisions_Affected': s['collision_count'],
        'Neighbors_Checked':   s['forbidden_count'],
        'Status':              'Ready to apply'
    } for s in suggestions]

    remaining_rows = [{
        'Source_Sector': c['Source_Key'],
        'Target_Sector': c['Target_Key'],
        'PCI':           c['PCI'],
        'EARFCN':        c['EARFCN'],
        'Distance_KM':   c['Distance_KM'],
        'Note':          'Still needs manual review'
    } for c in post_fix]

    with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
        pd.DataFrame(suggestions_rows).to_excel(
            writer, sheet_name='PCI_Fix_Suggestions', index=False)
        if remaining_rows:
            pd.DataFrame(remaining_rows).to_excel(
                writer, sheet_name='Remaining_Collisions', index=False)
        else:
            pd.DataFrame([{'Result': 'All collisions resolved — no remaining issues'}]).to_excel(
                writer, sheet_name='Remaining_Collisions', index=False)

    return {
        "status":                "success",
        "report_saved_to":       out_path,
        "suggestions_exported":  len(suggestions_rows),
        "remaining_collisions":  len(remaining_rows),
        "sheets":                ["PCI_Fix_Suggestions", "Remaining_Collisions"]
    }
