"""
scripts/cleanup_duplicates.py
-----------------------------
Identifica e remove posts não publicados que:
1. Possuem uma versão idêntica já publicada (mesmo versículo, hash ou mesma referência bíblica/autor).
2. Estão duplicados entre posts não publicados (mantendo o mais recente/completo).
Remove também os registros correspondentes da tabela 'queue'.
"""
import argparse
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

# Adiciona raiz do projeto ao path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import DB_PATH


def normalize_ref(ref: str) -> str:
    """Normaliza referências bíblicas e nomes de santos/autores para comparação estrita."""
    if not ref:
        return ""
    # Remove acentos
    r = unicodedata.normalize("NFKD", ref).encode("ascii", "ignore").decode("utf-8").lower()
    # Remove datas entre parênteses como (12/10) ou (13/10) ou - 21/10
    r = re.sub(r"\(\s*\d{1,2}\s*/\s*\d{1,2}\s*\)", "", r)
    r = re.sub(r"-\s*\d{1,2}\s*/\s*\d{1,2}", "", r)
    # Remove prefixos como 'evangelho (' ou 'santo do dia:'
    r = re.sub(r"^evangelho\s*\(?", "", r)
    r = re.sub(r"[\(\)]", "", r)
    # Normaliza pontuação e espaços
    r = re.sub(r"[:,\.]", " ", r)
    r = re.sub(r"\s+", " ", r).strip()
    return r


def find_and_clean_duplicates(db_path: Path, apply_changes: bool = False):
    print(f"=== Analisando Banco de Dados: {db_path} ===")
    if not Path(db_path).is_file():
        print(f"Erro: Arquivo do banco de dados não encontrado: {db_path}")
        return

    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row

    # 1. Carrega todos os posts com informações do verso associado
    query = """
        SELECT 
            p.id AS post_id,
            p.verse_id,
            p.status AS post_status,
            p.created_at,
            p.published_at,
            p.formatted_text,
            p.image_path,
            p.video_path,
            v.reference,
            v.source,
            v.hash AS content_hash,
            v.text AS verse_text
        FROM posts p
        LEFT JOIN verses v ON v.id = p.verse_id
        ORDER BY p.id ASC
    """
    posts = con.execute(query).fetchall()
    print(f"Total de posts encontrados: {len(posts)}")

    published_posts = []
    unpublished_posts = []

    for p in posts:
        # Critério de publicado: status = 'published' ou data de publicação preenchida
        is_published = (p["post_status"] == "published") or bool(p["published_at"] and str(p["published_at"]).strip())
        if is_published:
            published_posts.append(p)
        else:
            unpublished_posts.append(p)

    print(f"Posts Publicados: {len(published_posts)}")
    print(f"Posts Não Publicados: {len(unpublished_posts)}\n")

    # Mapeia publicações já realizadas por:
    # 1) verse_id
    # 2) content_hash
    # 3) ref_normalized
    pub_verse_ids = set()
    pub_hashes = set()
    pub_normalized_refs = {}

    for p in published_posts:
        if p["verse_id"]:
            pub_verse_ids.add(p["verse_id"])
        if p["content_hash"]:
            pub_hashes.add(p["content_hash"])
        r_norm = normalize_ref(p["reference"])
        if r_norm:
            pub_normalized_refs[r_norm] = p

    to_delete = []
    to_keep = []

    # Dicionário para agrupar duplicatas entre posts não publicados
    unpub_groups = {}

    for p in unpublished_posts:
        post_id = p["post_id"]
        v_id = p["verse_id"]
        c_hash = p["content_hash"]
        r_norm = normalize_ref(p["reference"])

        # Caso 1: Versão idêntica já foi publicada!
        is_dupe_of_published = False
        reason = ""

        if v_id and v_id in pub_verse_ids:
            is_dupe_of_published = True
            reason = f"Mesmo verse_id ({v_id}) já publicado anteriormente"
        elif c_hash and c_hash in pub_hashes:
            is_dupe_of_published = True
            reason = f"Mesmo content_hash já publicado anteriormente"
        elif r_norm and r_norm in pub_normalized_refs:
            pub_match = pub_normalized_refs[r_norm]
            is_dupe_of_published = True
            reason = f"Mesma referência bíblica/tema ('{p['reference']}') já publicado no post #{pub_match['post_id']} em {pub_match['published_at']}"

        if is_dupe_of_published:
            to_delete.append((p, f"Duplicata de post já publicado: {reason}"))
            continue

        # Agrupa para checar duplicidade entre os não-publicados
        group_key = r_norm or v_id or p["formatted_text"]
        if group_key not in unpub_groups:
            unpub_groups[group_key] = []
        unpub_groups[group_key].append(p)

    # Caso 2: Duplicidade entre posts não publicados (mantém o mais completo/recente)
    for group_key, items in unpub_groups.items():
        if len(items) == 1:
            to_keep.append(items[0])
        else:
            def score_post(pt):
                has_video = 1 if (pt["video_path"] and Path(pt["video_path"]).is_file()) else 0
                has_image = 1 if (pt["image_path"] and Path(pt["image_path"]).is_file()) else 0
                return (has_video, has_image, pt["post_id"])

            sorted_items = sorted(items, key=score_post, reverse=True)
            chosen_best = sorted_items[0]
            to_keep.append(chosen_best)

            for dupe in sorted_items[1:]:
                to_delete.append((dupe, f"Duplicata interna de post não publicado (mantido #{chosen_best['post_id']})"))

    print("=" * 65)
    print(f"RELATÓRIO: {len(to_delete)} POSTS IDENTIFICADOS PARA EXCLUSÃO")
    print("=" * 65)

    for item, reason in to_delete:
        ref_title = item["reference"] or "Sem Referência"
        print(f"[-] POST #{item['post_id']:04d} | Status: {item['post_status']} | Ref: {ref_title}")
        print(f"    Motivo: {reason}")
        if item["image_path"]:
            print(f"    Imagem: {item['image_path']}")
        if item["video_path"]:
            print(f"    Vídeo:  {item['video_path']}")
        print()

    print("=" * 65)
    print(f"POSTS QUE SERÃO MANTIDOS: {len(to_keep)} posts não publicados únicos")
    print("=" * 65)
    for k in to_keep:
        print(f"[+] POST #{k['post_id']:04d} | Status: {k['post_status']} | Ref: {k['reference']}")

    if not to_delete:
        print("\nNenhuma duplicata encontrada. Banco de dados já está limpo!")
        con.close()
        return

    if not apply_changes:
        print(f"\n[DRY-RUN] Simulação concluída. {len(to_delete)} posts seriam excluídos.")
        print("Execute com '--apply' para confirmar e efetivar a exclusão.")
        con.close()
        return

    # Executa a exclusão
    print("\n[APPLY] Executando exclusão no banco de dados...")
    del_ids = [item["post_id"] for item, _ in to_delete]
    
    # 1. Remove da tabela queue
    cur_q = con.cursor()
    cur_q.execute(f"DELETE FROM queue WHERE post_id IN ({','.join(['?'] * len(del_ids))})", del_ids)
    q_deleted = cur_q.rowcount
    
    # 2. Remove da tabela posts
    cur_p = con.cursor()
    cur_p.execute(f"DELETE FROM posts WHERE id IN ({','.join(['?'] * len(del_ids))})", del_ids)
    p_deleted = cur_p.rowcount

    con.commit()
    con.close()

    print(f"Sucesso! {p_deleted} posts e {q_deleted} registros na fila excluídos permanentemente.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Limpeza de posts duplicados.")
    parser.add_argument("--apply", action="store_true", help="Aplica a exclusão no banco.")
    parser.add_argument("--db", type=str, default="", help="Caminho customizado do banco de dados.")
    args = parser.parse_args()

    target_db = Path(args.db) if args.db else DB_PATH
    find_and_clean_duplicates(target_db, apply_changes=args.apply)

