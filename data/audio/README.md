# Músicas de Fundo — Bible Reels

Coloque apenas arquivos de áudio (`.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`) com **licença comercial comprovada** nesta pasta `data/audio/` e registre cada faixa em `data/audio/LICENSES.json`.

### Regras obrigatórias de conformidade
1. **Nenhuma faixa é reproduzida** sem registro válido em `data/audio/LICENSES.json` com `commercial_use: true`, `license` (ex.: `CC0 1.0`, `CC BY 4.0`, `YouTube Audio Library`, `Pixabay Content License`, `Epidemic Sound`) e `source_url`.
2. Se não houver faixas licenciadas disponíveis, os vídeos e carrosséis são gerados automaticamente **apenas com narração**, sem música de fundo.
3. Nunca baixe músicas comerciais ou protegidas do YouTube/plataformas de streaming.
4. Execute a auditoria antes de publicar:
   ```powershell
   .venv\Scripts\python.exe scripts\audit_licenses.py
   ```
