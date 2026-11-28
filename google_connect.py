"""Connect a desktop Google OAuth client with explicit scopes and PKCE."""
import argparse
import os
from pathlib import Path

def main():
    from google_auth_oauthlib.flow import InstalledAppFlow
    parser=argparse.ArgumentParser()
    parser.add_argument("client_json")
    parser.add_argument("token_file")
    parser.add_argument("--calendar",action="store_true")
    parser.add_argument("--send",action="store_true")
    parser.add_argument("--inbox",action="store_true")
    args=parser.parse_args()
    scopes=[url for use,url in ((args.calendar,"calendar.events.readonly"),(args.send,"gmail.send"),(args.inbox,"gmail.readonly")) if use]
    if not scopes:
        parser.error("Choose at least one scope")
    flow=InstalledAppFlow.from_client_secrets_file(args.client_json,
        scopes=["https://www.googleapis.com/auth/"+s for s in scopes],autogenerate_code_verifier=True)
    creds=flow.run_local_server(host="127.0.0.1",port=0,access_type="offline",prompt="consent")
    output=Path(args.token_file)
    from credentials_store import write
    write(output,creds.to_json())
if __name__=="__main__":
    main()

