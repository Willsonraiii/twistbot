"""Run ONCE on your laptop (needs a browser). Creates token.json -> copy to ./data/ on the VPS.
pip install google-auth-oauthlib ; put client_secret.json (OAuth Desktop app) next to this file."""
from google_auth_oauthlib.flow import InstalledAppFlow
flow = InstalledAppFlow.from_client_secrets_file(
    "client_secret.json", ["https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0)
open("token.json", "w").write(creds.to_json())
print("Saved token.json")
