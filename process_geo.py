import os
import base64
import datetime
import json
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from bs4 import BeautifulSoup

# Cargar variables de entorno
load_dotenv()

SCOPES = [os.getenv("SCOPES")]
SENDER = os.getenv("SENDER")

def extract_body(payload):
    """Extrae recursivamente el cuerpo del correo (HTML o texto plano)."""
    if 'parts' in payload:
        for part in payload['parts']:
            content = extract_body(part)
            if content:
                return content
    else:
        mime = payload.get('mimeType', '')
        body = payload.get('body', {}).get('data', '')
        if body and mime in ('text/html', 'text/plain'):
            content = base64.urlsafe_b64decode(body).decode('utf-8', errors='ignore')
            if mime == 'text/html':
                return content
            else:
                return BeautifulSoup(content, 'html.parser').prettify()
    return None

def clean_article(html, filename):
    """Limpia el artículo extraído del correo y lo guarda."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(separator="\n", strip=True)

    start_index = text.lower().find("geopolitical futures")
    if start_index == -1:
        print(f"No se encontró inicio en {filename}")
        return

    end_index = text.lower().find("aviso declinación de responsabilidad")
    if end_index == -1:
        end_index = len(text)

    article_text = text[start_index:end_index]

    lines = [line.strip() for line in article_text.split("\n") if line.strip()]
    to_remove = ["geopolitical futures", "view on website", "open as pdf"]
    clean_lines = [l for l in lines if all(r.lower() not in l.lower() for r in to_remove)]

    title = clean_lines[0] if clean_lines else "Artículo sin título"
    paragraphs = clean_lines[1:]

    clean_html = f"""
    <html>
    <head><meta charset="UTF-8"></head>
    <body>
        <h2>{title}</h2>
    """
    for p in paragraphs:
        clean_html += f"    <p>{p}</p>\n"

    clean_html += """
    </body>
    </html>
    """

    base, ext = os.path.splitext(filename)
    output_file = f"{base}_clean{ext}"
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(clean_html)

    print(f">>> Guardado limpio en {output_file}")

def main():
    print(">>> Script iniciado")

    creds = None

    # Cargar token.json desde .env si existe
    token_json_str = os.getenv("TOKEN_JSON")
    if token_json_str:
        creds = Credentials.from_authorized_user_info(json.loads(token_json_str), SCOPES)

    # Si no es válido, cargar credenciales.json desde .env
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            credentials_json_str = os.getenv("CREDENTIALS_JSON")
            if not credentials_json_str:
                raise FileNotFoundError("No se encontró CREDENTIALS_JSON en el .env")
            credentials_info = json.loads(credentials_json_str)
            flow = InstalledAppFlow.from_client_config(credentials_info, SCOPES)
            creds = flow.run_local_server(port=0)

    service = build('gmail', 'v1', credentials=creds)

    # Filtrar últimos 3 días
    three_days_ago = (datetime.date.today() - datetime.timedelta(days=3)).strftime("%Y/%m/%d")
    query = f"from:{SENDER} after:{three_days_ago}"
    print(f">>> Query usada: {query}")

    all_msgs = []
    page_token = None
    while True:
        resp = service.users().messages().list(
            userId='me', q=query, maxResults=10, pageToken=page_token
        ).execute()
        msgs = resp.get('messages', [])
        if not msgs:
            break
        all_msgs.extend(msgs)
        page_token = resp.get('nextPageToken')
        if not page_token:
            break

    print(f">>> Total mensajes encontrados: {len(all_msgs)}")

    for msg in all_msgs:
        txt = service.users().messages().get(userId='me', id=msg['id'], format='full').execute()
        headers = txt['payload']['headers']
        subject = next((h['value'] for h in headers if h['name'] == 'Subject'), None)

        print(f"\n>>> Procesando mensaje: {subject}")

        html_content = extract_body(txt['payload'])
        if not html_content:
            continue

        ts = int(txt.get('internalDate', '0'))
        dt = datetime.datetime.fromtimestamp(ts/1000)
        timestamp_str = dt.strftime('%Y%m%d_%H%M%S')
        filename = f"correo_{timestamp_str}_{msg['id']}.html"

        with open(filename, 'w', encoding='utf-8') as f:
            f.write(html_content)
        print(f"    Guardado original en {filename}")

        clean_article(html_content, filename)

if __name__ == '__main__':
    main()
