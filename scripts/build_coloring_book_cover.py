import os
from PIL import Image
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.lib import colors

# Dimensões exatas Amazon KDP para 74 páginas (Papel branco P&B)
# Bleed: 0.125 in em cada borda
# Largura: 0.125 (bleed) + 8.5 (contracapa) + 0.167 (lombada) + 8.5 (capa) + 0.125 (bleed) = 17.417 in
# Altura: 0.125 (bleed) + 11.0 (altura) + 0.125 (bleed) = 11.250 in

TOTAL_WIDTH = 17.417 * inch
TOTAL_HEIGHT = 11.250 * inch
BLEED = 0.125 * inch
PAGE_W = 8.5 * inch
PAGE_H = 11.0 * inch
SPINE_W = 0.167 * inch

def create_kdp_cover(output_pdf_path, cover_art_path=None):
    os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
    c = canvas.Canvas(output_pdf_path, pagesize=(TOTAL_WIDTH, TOTAL_HEIGHT))
    
    # 1. Fundo Geral: Degradê / Cor sólida vibrante acolhedora (Azul Céu Suave / Celeste)
    c.setFillColor(colors.HexColor("#3A7BD5")) # Azul vivo infantil
    c.rect(0, 0, TOTAL_WIDTH, TOTAL_HEIGHT, fill=1, stroke=0)
    
    # Faixa decorativa inferior
    c.setFillColor(colors.HexColor("#2A60A8"))
    c.rect(0, 0, TOTAL_WIDTH, 1.2 * inch, fill=1, stroke=0)
    
    # Posições de referência:
    # Contracapa: x de BLEED até BLEED + PAGE_W
    # Lombada: x de BLEED + PAGE_W até BLEED + PAGE_W + SPINE_W
    # Capa frontal: x de BLEED + PAGE_W + SPINE_W até TOTAL_WIDTH - BLEED
    back_x = BLEED
    spine_x = BLEED + PAGE_W
    front_x = BLEED + PAGE_W + SPINE_W
    
    # =========================================================================
    # CAPA FRONTAL (Lado Direito)
    # =========================================================================
    front_center_x = front_x + (PAGE_W / 2.0)
    
    # Título Principal
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 34)
    c.drawCentredString(front_center_x, TOTAL_HEIGHT - BLEED - 1.2 * inch, "GRANDES HISTÓRIAS")
    c.setFillColor(colors.HexColor("#FFDF00")) # Amarelo dourado vivo
    c.setFont("Helvetica-Bold", 40)
    c.drawCentredString(front_center_x, TOTAL_HEIGHT - BLEED - 1.8 * inch, "DA BÍBLIA")
    
    # Faixa de Subtítulo
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(front_center_x, TOTAL_HEIGHT - BLEED - 2.25 * inch, "LIVRO DE COLORIR PARA CRIANÇAS")
    
    # Área de Destaque da Arte Frontal
    art_box_w = 6.2 * inch
    art_box_h = 5.2 * inch
    art_box_x = front_center_x - (art_box_w / 2.0)
    art_box_y = TOTAL_HEIGHT - BLEED - 2.5 * inch - art_box_h
    
    # Moldura branca arredondada
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#FFDF00"))
    c.setLineWidth(4)
    c.roundRect(art_box_x, art_box_y, art_box_w, art_box_h, 16, fill=1, stroke=1)
    
    # Se houver imagem da arca ou arte colorida
    if cover_art_path and os.path.exists(cover_art_path):
        pad = 8
        c.drawImage(
            cover_art_path,
            art_box_x + pad,
            art_box_y + pad,
            width=art_box_w - (2 * pad),
            height=art_box_h - (2 * pad),
            preserveAspectRatio=True,
            anchor='c'
        )
    else:
        # Usar a arte da Arca processada se existir
        sample_img = "data/coloring_book/processed_images/01_arca_de_noe.png"
        if os.path.exists(sample_img):
            pad = 8
            c.drawImage(
                sample_img,
                art_box_x + pad,
                art_box_y + pad,
                width=art_box_w - (2 * pad),
                height=art_box_h - (2 * pad),
                preserveAspectRatio=True,
                anchor='c'
            )
            
    # Selos / Badges de Destaque na Capa
    badge_y = art_box_y - 0.75 * inch
    c.setFillColor(colors.HexColor("#FF5252")) # Vermelho coral vibrante
    c.roundRect(front_center_x - 2.8 * inch, badge_y, 5.6 * inch, 0.45 * inch, 10, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(front_center_x, badge_y + 10, "★ 35 LINDAS HISTÓRIAS COM VERSÍCULOS BÍBLICOS ★")
    
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(front_center_x, 0.5 * inch, "Páginas com verso em branco • Papel ideal para lápis e giz")
    
    # =========================================================================
    # CONTRACAPA (Lado Esquerdo)
    # =========================================================================
    back_center_x = back_x + (PAGE_W / 2.0)
    
    # Título da contracapa
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 24)
    c.drawCentredString(back_center_x, TOTAL_HEIGHT - BLEED - 1.2 * inch, "Uma Aventura Bíblica em Cores!")
    
    # Texto explicativo para os pais
    c.setFont("Helvetica", 12)
    text_y = TOTAL_HEIGHT - BLEED - 1.7 * inch
    lines = [
        "Apresente as verdades da Palavra de Deus aos pequenos de forma",
        "divertida, criativa e inesquecível! Este livro foi desenvolvido com",
        "carinho para inspirar a fé e a imaginação das crianças.",
        "",
        "✓ 35 ilustrações grandes com traços firmes e fáceis de pintar",
        "✓ Versículos bíblicos edificantes em cada página",
        "✓ Verso em branco para evitar manchas na próxima ilustração",
        "✓ Página exclusiva de Teste de Cores para lápis e canetinhas",
        "✓ Histórias do Antigo e Novo Testamento: Noé, Davi, Daniel, Jesus e mais!"
    ]
    for line in lines:
        if line.startswith("✓"):
            c.setFont("Helvetica-Bold", 11)
            c.drawCentredString(back_center_x, text_y, line)
        else:
            c.setFont("Helvetica", 11)
            c.drawCentredString(back_center_x, text_y, line)
        text_y -= 18
        
    # Amostras do miolo na contracapa (3 miniaturas)
    sample_images = [
        "data/coloring_book/processed_images/02_a_criacao.png",
        "data/coloring_book/processed_images/14_rainha_ester.png",
        "data/coloring_book/processed_images/35_grande_comissao.png"
    ]
    
    thumb_w = 1.8 * inch
    thumb_h = 2.4 * inch
    thumb_start_x = back_center_x - (1.5 * thumb_w + 16)
    thumb_y = text_y - 2.8 * inch
    
    for idx, simg in enumerate(sample_images):
        if os.path.exists(simg):
            tx = thumb_start_x + idx * (thumb_w + 16)
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#FFDF00"))
            c.setLineWidth(2)
            c.roundRect(tx, thumb_y, thumb_w, thumb_h, 8, fill=1, stroke=1)
            c.drawImage(simg, tx + 4, thumb_y + 4, width=thumb_w - 8, height=thumb_h - 8, preserveAspectRatio=True, anchor='c')
            
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Oblique", 11)
    c.drawCentredString(back_center_x, thumb_y - 25, "Espie algumas páginas por dentro!")
    
    # Área reservada para código de barras do KDP (canto inferior direito da contracapa)
    # KDP imprime o código de barras em: 2 in x 1.2 in a 0.25 in da margem inferior
    # Deixamos essa área limpa
    
    # =========================================================================
    # LOMBADA (Centro)
    # =========================================================================
    # Lombada com cor sólida amarela para contraste elegante
    c.setFillColor(colors.HexColor("#FFB300"))
    c.rect(spine_x, 0, SPINE_W, TOTAL_HEIGHT, fill=1, stroke=0)
    
    c.save()
    print(f"Capa KDP gerada com sucesso: {output_pdf_path}")

if __name__ == "__main__":
    out_pdf = "output/coloring_book/capa_completa_kdp.pdf"
    create_kdp_cover(out_pdf)
