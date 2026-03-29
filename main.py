# main.py
import os
from dotenv import load_dotenv
from agent import run_agent

load_dotenv()  # reads ANTHROPIC_API_KEY from .env

def main():
    print("\n PCI Clash Agent — type 'quit' to exit\n")
    print(" Example prompts:")
    print("   → Analyze networkcsv.csv for PCI issues using cellrel.csv")
    print("   → Generate a collision map")
    print("   → Export an Excel report")
    print("   → Break down conflicts by vendor\n")

    while True:
        try:
            user_input = input("You: ").strip()
            if not user_input: continue
            if user_input.lower() in ('quit', 'exit', 'q'): break
            run_agent(user_input)
        except KeyboardInterrupt:
            print("\n Exiting.")
            break

if __name__ == "__main__":
    main()
