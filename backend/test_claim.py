from app.runtime_grounding import claim_violations

text = ("ZenolithAI here. I can access the dedicated Windows account, specifically the ZenolithAI profile on this PC. "
        "As for a VM/access view tool, I don't have any such tool currently integrated or running within my system. "
        "My main focus is on being a companion system and supporting Daeryn/DaeliaCyberPunk in various tasks and activities.")
asked = "seeing if you can access your dedicated windows acc, and if you have a vm/access view tool."

violations = claim_violations(text, user_text=asked)
print(f"Violations: {violations}")
