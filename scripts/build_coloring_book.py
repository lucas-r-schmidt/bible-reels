import os
import json
from PIL import Image, ImageEnhance
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.lib import colors

PAGE_WIDTH = 8.5 * inch
PAGE_HEIGHT = 11.0 * inch

def preprocess_image(input_path, output_path):
    """Binariza a imagem para traços pretos 100% nítidos e fundo branco puro a 300 DPI."""
    img = Image.open(input_path).convert("L")
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(2.2)
    threshold = 210
    img = img.point(lambda p: 255 if p > threshold else 0)
    img = img.convert("RGB")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    img.save(output_path, dpi=(300, 300))
    return output_path

def draw_wrapped_text(c, text, x, y, max_width, line_height, font_name="Helvetica", font_size=12):
    """Escreve texto com quebra automática de linhas."""
    c.setFont(font_name, font_size)
    words = text.split()
    lines = []
    current_line = []
    
    for word in words:
        test_line = " ".join(current_line + [word])
        if c.stringWidth(test_line, font_name, font_size) <= max_width:
            current_line.append(word)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [word]
    if current_line:
        lines.append(" ".join(current_line))
        
    curr_y = y
    for line in lines:
        c.drawString(x, curr_y, line)
        curr_y -= line_height
    return curr_y

def build_full_book(scenes_json_path, raw_images_dir, processed_dir, output_pdf_path):
    with open(scenes_json_path, "r", encoding="utf-8") as f:
        scenes = json.load(f)
        
    os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
    c = canvas.Canvas(output_pdf_path, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    
    margin_x = 0.6 * inch
    margin_bottom = 0.7 * inch
    margin_top = 0.6 * inch
    
    # -------------------------------------------------------------
    # PÁGINA 1: FOLHA DE ROSTO / PERTENCE A
    # -------------------------------------------------------------
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - 180, "GRANDES HISTÓRIAS DA BÍBLIA")
    c.setFont("Helvetica", 18)
    c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - 215, "Livro de Colorir e Histórias para Crianças")
    
    # Caixa decorativa para o nome
    box_w = 4.5 * inch
    box_h = 1.4 * inch
    c.setStrokeColor(colors.black)
    c.setLineWidth(1.5)
    c.roundRect((PAGE_WIDTH - box_w) / 2.0, PAGE_HEIGHT - 400, box_w, box_h, 10, stroke=1, fill=0)
    
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - 330, "ESTE LIVRO PERTENCE A:")
    c.setLineWidth(1)
    c.line((PAGE_WIDTH - box_w) / 2.0 + 30, PAGE_HEIGHT - 370, (PAGE_WIDTH + box_w) / 2.0 - 30, PAGE_HEIGHT - 370)
    
    c.setFont("Helvetica-Oblique", 11)
    c.drawCentredString(PAGE_WIDTH / 2.0, 100, "Que cada história e cada cor aproximem o seu coração do amor de Deus.")
    c.showPage()
    
    # PÁGINA 2: Verso em branco inicial
    c.showPage()
    
    # -------------------------------------------------------------
    # PÁGINA 3: TESTE DE CORES
    # -------------------------------------------------------------
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - 100, "TESTE DE CORES")
    c.setFont("Helvetica", 11)
    c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - 125, "Use este espaço para testar seus lápis e canetinhas favoritos:")
    
    cols, rows = 4, 6
    cell_w, cell_h = 70, 70
    start_x = (PAGE_WIDTH - (cols * (cell_w + 18))) / 2.0
    start_y = PAGE_HEIGHT - 200
    
    c.setLineWidth(1.2)
    for r in range(rows):
        for col_idx in range(cols):
            x = start_x + col_idx * (cell_w + 18)
            y = start_y - r * (cell_h + 18)
            c.roundRect(x, y, cell_w, cell_h, 6, stroke=1, fill=0)
            
    c.setFont("Helvetica-Oblique", 10)
    c.drawCentredString(PAGE_WIDTH / 2.0, 80, "Dica para os pais: Leia a historinha na página ao lado antes da criança pintar!")
    c.showPage()
    
    # PÁGINA 4: Verso em branco
    c.showPage()
    
    # -------------------------------------------------------------
    # PÁGINAS DE CONTEÚDO (HISTÓRIA + ARTE)
    # -------------------------------------------------------------
    page_number = 1
    total_processed = 0
    
    for scene in scenes:
        raw_file = os.path.join(raw_images_dir, scene["filename"])
        if not os.path.exists(raw_file):
            alt_file = raw_file.replace(".jpg", ".png")
            if os.path.exists(alt_file):
                raw_file = alt_file
                
        if not os.path.exists(raw_file):
            print(f"[AVISO] Imagem ausente: {scene['filename']}")
            continue
            
        proc_file = os.path.join(processed_dir, os.path.basename(raw_file).rsplit(".", 1)[0] + ".png")
        preprocess_image(raw_file, proc_file)
        
        # =========================================================
        # PÁGINA ESQUERDA (Par): A HISTÓRIA E A ORAÇÃO
        # =========================================================
        story_margin_x = 1.0 * inch
        content_w = PAGE_WIDTH - (2 * story_margin_x)
        
        # Cabeçalho decorativo
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(colors.HexColor("#707070"))
        c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - margin_top - 30, "MOMENTO DEVOCIONAL EM FAMÍLIA")
        
        # Título da História
        c.setFont("Helvetica-Bold", 22)
        c.setFillColor(colors.black)
        c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - margin_top - 65, scene["title"].upper())
        
        # Referência Bíblica
        c.setFont("Helvetica-Oblique", 11)
        c.setFillColor(colors.HexColor("#505050"))
        c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - margin_top - 85, f"Passagem Bíblica: {scene['ref']}")
        
        # Linha decorativa
        c.setLineWidth(1)
        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.line(story_margin_x + 30, PAGE_HEIGHT - margin_top - 100, PAGE_WIDTH - story_margin_x - 30, PAGE_HEIGHT - margin_top - 100)
        
        # Texto da História (Parágrafo em fonte confortável)
        story_text = scene.get("story", "")
        c.setFillColor(colors.black)
        draw_y = PAGE_HEIGHT - margin_top - 145
        draw_y = draw_wrapped_text(c, story_text, story_margin_x, draw_y, content_w, 20, font_name="Helvetica", font_size=13)
        
        # Caixa de Oração / Reflexão
        prayer_text = scene.get("prayer", "")
        box_y = draw_y - 40
        prayer_box_h = 100
        prayer_box_y = box_y - prayer_box_h
        
        c.setStrokeColor(colors.black)
        c.setLineWidth(1.2)
        c.roundRect(story_margin_x, prayer_box_y, content_w, prayer_box_h, 8, stroke=1, fill=0)
        
        c.setFont("Helvetica-Bold", 12)
        c.drawString(story_margin_x + 16, prayer_box_y + prayer_box_h - 22, "★ Minha Pequena Oração:")
        
        draw_wrapped_text(c, f'"{prayer_text}"', story_margin_x + 16, prayer_box_y + prayer_box_h - 44, content_w - 32, 18, font_name="Helvetica-Oblique", font_size=11)
        
        # Rodapé da página esquerda
        c.setFont("Helvetica-Oblique", 9)
        c.setFillColor(colors.HexColor("#909090"))
        c.drawCentredString(PAGE_WIDTH / 2.0, margin_bottom + 10, "Página reservada para ler antes de colorir a ilustração ao lado")
        c.setFillColor(colors.black)
        c.showPage()
        
        # =========================================================
        # PÁGINA DIREITA (Ímpar): A ILUSTRAÇÃO DE COLORIR
        # =========================================================
        c.setFont("Helvetica-Bold", 22)
        c.drawCentredString(PAGE_WIDTH / 2.0, PAGE_HEIGHT - margin_top - 20, scene["title"].upper())
        
        box_x = margin_x
        box_y = margin_bottom + 65
        box_w = PAGE_WIDTH - (2 * margin_x)
        box_h = PAGE_HEIGHT - margin_top - 55 - box_y
        
        c.setStrokeColor(colors.black)
        c.setLineWidth(1.5)
        c.roundRect(box_x, box_y, box_w, box_h, 8, stroke=1, fill=0)
        
        pad = 8
        c.drawImage(
            proc_file,
            box_x + pad,
            box_y + pad,
            width=box_w - (2 * pad),
            height=box_h - (2 * pad),
            preserveAspectRatio=True,
            anchor='c'
        )
        
        c.setFont("Helvetica-Oblique", 12)
        c.drawCentredString(PAGE_WIDTH / 2.0, margin_bottom + 40, f'"{scene["verse"]}"')
        c.setFont("Helvetica-Bold", 10)
        c.drawCentredString(PAGE_WIDTH / 2.0, margin_bottom + 25, scene["ref"])
        
        c.setFont("Helvetica", 9)
        c.drawCentredString(PAGE_WIDTH / 2.0, margin_bottom, str(page_number))
        c.showPage()
        
        page_number += 1
        total_processed += 1
        
    c.save()
    print(f"Livro Enriquecido compilado com sucesso ({total_processed} histórias e ilustrações): {output_pdf_path}")

if __name__ == "__main__":
    scenes_path = "data/coloring_book/scenes_vol1.json"
    raw_dir = "data/coloring_book/raw_images"
    proc_dir = "data/coloring_book/processed_images"
    pdf_out = "output/coloring_book/livro_completo_vol1.pdf"
    
    build_full_book(scenes_path, raw_dir, proc_dir, pdf_out)
