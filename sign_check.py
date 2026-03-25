import os
import glob
import json
import shutil
import base64
import requests
import re
from google import genai
from google.genai import types
import PIL.Image
from pdf2image import convert_from_path
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from typing import List, Optional, Dict

load_dotenv()

# Configuration
POPPLER_PATH = r"C:\poppler\Library\bin"
TEMP_DIR = "_temp_pages"
OLLAMA_URL = "http://localhost:11434/api/chat"
VISION_MODEL = "glm-ocr"
TEXT_MODEL = "phi4:latest"
REPORT_FILE = "metadata_report.json"
USE_GEMINI_EVAL = True # Set to True to enable the Phase 3 cloud auditor

# 1. Define our schema for validation (Optimized for Document Chains)
class SignatureDetail(BaseModel):
    name: Optional[str] = Field(default=None, description="Name of the person or entity signing")
    date: Optional[str] = Field(default=None, description="The date associated with the signature")
    location: Optional[str] = Field(default=None, description="Geometric location on the page (e.g. 'Bottom Left')")
    summary: Optional[str] = Field(default=None, description="AI reasoning for identifying this signature")

class DocumentMetadata(BaseModel):
    file_name: str = Field(description="The name of the source PDF file")
    page_number: int = Field(description="The page number within the document")
    document_category: str = Field(description="Category of the document, e.g. 'Legal', 'Contract', 'Financial'")
    document_title: str = Field(description="The specific formal title found on the document")
    document_summary: str = Field(description="A concise summary of what is happening on this page")
    signatures_present: bool = Field(description="True if any handwritten signatures are found")
    signatories: List[SignatureDetail] = Field(default_factory=list, description="List of signatures and their specific details")
    key_entities: Dict[str, str] = Field(default_factory=dict, description="Key parties identified, e.g. {'Seller': 'Name', 'Buyer': 'Name'}")

def encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

def call_ollama(model, content, images=None, response_format=None):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "stream": False
    }
    if images:
        payload["messages"][0]["images"] = images
    if response_format == "json":
        payload["format"] = "json"
        
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=300)
        response.raise_for_status()
        return response.json().get("message", {}).get("content", "")
    except Exception as e:
        print(f"    ! Error calling Ollama ({model}): {e}")
        return ""

def evaluate_with_gemini(image_path, local_metadata):
    """Phase 3: Uses Gemini to cross-check and correct local metadata."""
    if not os.environ.get("GEMINI_API_KEY"):
        print("    [!] GEMINI_API_KEY missing. Skipping Phase 3 Evaluation.")
        return local_metadata
    
    try:
        client = genai.Client()
        img = PIL.Image.open(image_path)
        
        eval_prompt = (
            "You are a high-accuracy document audit expert. Compare the provided JSON metadata with the actual document image.\n"
            "Identify any inaccuracies in the document_category, document_title, signatures, or dates.\n"
            "Return the FINAL VERIFIED JSON object following the EXACT schema provided.\n\n"
            f"Schema: {DocumentMetadata.model_json_schema()}\n"
            f"Current Local Metadata: {json.dumps(local_metadata)}\n"
        )
        
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[img, eval_prompt],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        
        verified_data = json.loads(response.text)
        # Ensure the script-provided file info stays intact
        verified_data["file_name"] = local_metadata["file_name"]
        verified_data["page_number"] = local_metadata["page_number"]
        return DocumentMetadata(**verified_data).model_dump()
    except Exception as e:
        print(f"    ! Gemini Evaluation error: {e}")
        return local_metadata

def extract_json_from_text(text):
    match = re.search(r'\{.*\}', text, re.DOTALL)
    return match.group(0) if match else text

def repair_and_validate_metadata(raw_text, file_name, page_num):
    """Uses a local text model to structure and validate metadata using Pydantic."""
    schema_json = DocumentMetadata.model_json_schema()
    
    repair_prompt = (
        f"Extract document metadata into this EXACT JSON schema: {json.dumps(schema_json)}\n\n"
        f"Mandatory Fields: Use '{file_name}' for file_name and {page_num} for page_number.\n"
        f"Raw Analysis:\n{raw_text}\n\n"
        "Output ONLY the JSON object."
    )
    
    print(f"    [Info] Structuring metadata with {TEXT_MODEL} (Enforced JSON)...")
    json_output = call_ollama(TEXT_MODEL, repair_prompt, response_format="json")
    
    try:
        clean_json = extract_json_from_text(json_output)
        data = json.loads(clean_json)
        data["file_name"] = file_name
        data["page_number"] = page_num
        return DocumentMetadata(**data).model_dump()
    except Exception as e:
        print(f"    ! Validation failed: {e}")
        return {
            "file_name": file_name,
            "page_number": page_num,
            "document_category": "Unknown",
            "document_title": "Unknown",
            "document_summary": "Extraction failed. Raw text: " + raw_text[:200],
            "signatures_present": "signature" in raw_text.lower(),
            "signatories": [],
            "key_entities": {}
        }

def main():
    print("Initializing Metadata Extraction Pipeline (Local Lead + Cloud Auditor)...")
    
    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
    os.makedirs(TEMP_DIR)
    
    raw_results = []
    pdffiles = glob.glob("*.pdf")
    
    if not pdffiles:
        print("No PDF files found.")
        return
        
    poppler_arg = POPPLER_PATH if os.path.exists(POPPLER_PATH) else None

    # PHASE 1: Vision (Natural Language Description)
    print(f"\n--- PHASE 1: Visual Analysis with {VISION_MODEL} ---")
    vision_prompt = (
        "Analyze this document image and create a detailed report for a downstream processing chain:\n"
        "1. Identify the document category (Legal, Financial, etc.) and its specific title.\n"
        "2. Identify all key parties involved (e.g. Seller, Buyer, Witness).\n"
        "3. Look for handwritten signatures. For each, identify the person signing, the date, and its location.\n"
        "4. Provide a 2-sentence summary of the page context.\n"
        "Output your findings clearly in plain text."
    )

    for pdf_file in pdffiles:
        print(f"Processing '{pdf_file}'...")
        try:
            images = convert_from_path(pdf_file, dpi=150, poppler_path=poppler_arg)
            for i, image in enumerate(images):
                page_num = i + 1
                image_path = os.path.join(TEMP_DIR, f"{os.path.splitext(pdf_file)[0]}_p{page_num}.png")
                image.save(image_path, "PNG")
                
                print(f"  Analyzing Page {page_num}...")
                raw_text = call_ollama(VISION_MODEL, vision_prompt, [encode_image(image_path)])
                if raw_text:
                    raw_results.append({
                        "pdf": pdf_file, 
                        "page": page_num, 
                        "text": raw_text,
                        "image_path": image_path
                    })
                    print("    [OK] Vision step complete.")
        except Exception as e:
            print(f"  ! Error: {e}")

    # PHASE 2: Structuring & Validation (Local LLM)
    print(f"\n--- PHASE 2: JSON Structuring with {TEXT_MODEL} + Pydantic ---")
    intermediate_report = []
    
    for entry in raw_results:
        print(f"Structuring '{entry['pdf']}' Page {entry['page']}...")
        metadata = repair_and_validate_metadata(entry["text"], entry["pdf"], entry["page"])
        entry["metadata"] = metadata
        print(f"    [OK] Structured as: {metadata.get('document_title')[:30]}...")

    # PHASE 3: High-Accuracy Evaluation (Gemini)
    final_report = {}
    if USE_GEMINI_EVAL:
        print(f"\n--- PHASE 3: High-Accuracy Evaluation with Gemini ---")
        for entry in raw_results:
            print(f"Evaluating '{entry['pdf']}' Page {entry['page']}...")
            verified_metadata = evaluate_with_gemini(entry["image_path"], entry["metadata"])
            
            pdf_name = entry["pdf"]
            if pdf_name not in final_report:
                final_report[pdf_name] = []
            
            final_report[pdf_name].append({
                "page_number": entry["page"],
                "metadata": verified_metadata
            })
            print(f"    [OK] Verified & Audited.")
    else:
        # Fallback to local-only if eval is disabled
        for entry in raw_results:
            pdf_name = entry["pdf"]
            if pdf_name not in final_report:
                final_report[pdf_name] = []
            final_report[pdf_name].append({
                "page_number": entry["page"],
                "metadata": entry["metadata"]
            })

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(final_report, f, indent=4)
        
    print(f"\nSuccess! Final audited metadata written to {REPORT_FILE}")

if __name__ == "__main__":
    main()
