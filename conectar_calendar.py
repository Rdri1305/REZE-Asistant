"""Script de un solo uso para autorizar Google Calendar y guardar token.json."""

from google_auth_oauthlib.flow import InstalledAppFlow

from src.calendario import SCOPES
from src.config import load_config


def main() -> None:
    config = load_config()
    if not config.calendar_credentials_path.exists():
        raise FileNotFoundError(
            f"No encontré {config.calendar_credentials_path}. Descárgalo desde Google Cloud Console."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(config.calendar_credentials_path), SCOPES)
    creds = flow.run_local_server(port=0)
    config.calendar_token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"✅ Listo. Token guardado en {config.calendar_token_path}")


if __name__ == "__main__":
    main()
