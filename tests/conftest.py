import os

# Tests always run on the synthetic demo catalogue, never on a dealer's imported or edited data.
os.environ["PLYPILOT_DATA"] = "demo"
