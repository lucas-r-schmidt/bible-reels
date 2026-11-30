import os
from dotenv import load_dotenv
from config.settings import ROOT_DIR
from src.publisher.buffer_api import _gql

load_dotenv(ROOT_DIR / ".env")

channels = [
    ("Instagram", "6abc43b6ea19ca0bde2aa1fe"),
    ("TikTok", "6abab674ea19ca0bde16b906"),
    ("YouTube", "6abab641ea19ca0bde16b3b8"),
]

for name, ch_id in channels:
    query = f"""
    query {{
        channel(id: "{ch_id}") {{
            id
            service
            name
            posts(input: {{ status: [scheduled, sent, error] }}) {{
                totalCount
                edges {{
                    node {{
                        id
                        status
                        dueAt
                        text
                    }}
                }}
            }}
        }}
    }}
    """
    try:
        data = _gql(query)
        ch = data.get("channel") or {}
        posts = (ch.get("posts") or {}).get("edges") or []
        print(f"=== {name} ({ch.get('service')}) - {len(posts)} posts recentes ===")
        for p in posts[:5]:
            node = p.get("node") or {}
            print(f"ID: {node.get('id')} | Status: {node.get('status')} | DueAt: {node.get('dueAt')} | Text: {str(node.get('text'))[:60]}")
    except Exception as e:
        print(f"Erro ao consultar {name}: {e}")
