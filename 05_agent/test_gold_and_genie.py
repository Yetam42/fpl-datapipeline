import os
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv

load_dotenv()
w = WorkspaceClient()
GENIE_SPACE_ID = os.environ["GENIE_SPACE_ID"]

test_prompts = [
    "Audit my current squad (WHERE `Is Current Squad` = true): list all 15 players with their position, selling price, status, suspension risk, next 3 opponents, and horizon score, plus my bank, free transfers, and available chips.",
    "What are the top 5 legal 1-for-1 transfer upgrades for my current squad ranked by horizon_index_gain?",
    "Who are the top 5 midfielders under £8.0m with Selection Probability >= 0.75 ranked by Horizon Index 3GW?",
]

for idx, prompt in enumerate(test_prompts, start=1):
    print(f"\n--- Test {idx}: {prompt} ---")
    msg = w.genie.start_conversation_and_wait(space_id=GENIE_SPACE_ID, content=prompt)
    for att in msg.attachments or []:
        if att.query:
            print("Generated SQL:\n", att.query.query)
        if att.text:
            print("Genie Summary:\n", att.text.content)
