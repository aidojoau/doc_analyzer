# 📝 Signature & Metadata Extraction Quick Start

This guide will help you get the local signature detection and metadata extraction pipeline up and running.

## 1. Prerequisites

### Install Poppler (Windows)
The script requires Poppler to convert PDFs to images.
1. Download the latest Poppler for Windows (e.g., from [github.com/oschwartz10612/poppler-windows](https://github.com/oschwartz10612/poppler-windows/releases)).
2. Extract it so that the `pdftoppm.exe` is located at `C:\poppler\Library\bin`.
   * *Note: If you have it elsewhere in your PATH, the script will automatically detect it.*

### Install & Setup Ollama
1. Download and install [Ollama](https://ollama.com/).
2. Open your terminal and download the required models:
   ```powershell
   # The Vision Model (for OCR and visual description)
   ollama pull glm-ocr:latest

   # The Text Model (for JSON structuring and validation)
   ollama pull phi4:latest
   ```

## 2. Setup the Python Environment

1. Ensure you have the virtual environment created and dependencies installed:
   ```powershell
   # If not already done:
   python -m venv venv
   .\venv\Scripts\activate
   pip install pdf2image requests python-dotenv pydantic PIL
   ```
2. (Optional) If you want to use the Gemini fallback, create a `.env` file in the same folder:
   ```env
   GEMINI_API_KEY=your_key_here
   ```

## 3. Running the Pipeline

Place your PDF files in the same directory as `sign_check.py` and run:

```powershell
.\venv\Scripts\activate
python sign_check.py
```

### What happens inside?
The script is optimized for local hardware and runs in two phases:
1. **Phase 1 (Vision)**: `glm-ocr` is loaded. It processes all PDFs at 150 DPI and creates raw text descriptions for every page.
2. **Phase 2 (Text)**: `glm-ocr` is unloaded and `phi4` is loaded. It takes the descriptions and structures them into validated JSON.

---

## 4. Understanding the Output

### `metadata_report.json`
The final structured data. Each entry includes:
- `document_type`: identifies if it's a Bill of Sale, Invoice, etc.
- `signatures_present`: boolean (True/False).
- `signature_details`: List of who signed, where they signed, and the AI's reasoning.
- `names`: Key companies or people found on the page.
- `dates`: All dates extracted from the text.
- `summary`: A concise overview of what is happening on that specific page.

### `_temp_pages/`
This folder contains the PNG images generated from your PDFs. 
**Pro-Tip:** Use these to manually verify the AI's findings. The summaries in the JSON report refer to these images directly.

## 5. Diagnostics
If you encounter errors or want to test a single image, run:
```powershell
python test_ollama.py
```
This will check if Ollama is responsive and test `glm-ocr` at different scales to ensure your GPU can handle the resolution.
