
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
import os, subprocess, requests, json, re, time, csv, io

load_dotenv()

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")

def ensure_ollama_running():
    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=2)
        return
    except:
        try:
            subprocess.Popen(["ollama", "serve"])
            time.sleep(3)
        except FileNotFoundError:
            print("⚠️ Ollama not found. Install it and ensure it's in PATH.")

def ensure_model():
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).json()
        if OLLAMA_MODEL not in str(tags):
            subprocess.run(["ollama", "pull", OLLAMA_MODEL])
    except Exception as e:
        print("⚠️ Could not verify/pull model:", e)

ensure_ollama_running()
ensure_model()

SYSTEM_PROMPT = '''Generate a SOAP checklist and SOAP note in strict JSON format:
{
  "checklist": {
    "case_name": string,
    "sections": [{
      "section_name": string,
      "rows": [{
        "student_field": string,
        "label": string,
        "case_item": string,
        "point_value": number,
        "guidance": string
      }]
    }]
  },
  "soap": {
    "subjective": string,
    "objective": string,
    "assessment": string,
    "plan": string
  }
}
Return ONLY JSON. No markdown, no explanation.'''

@app.post("/generate")
async def generate(data: dict):
    disease = data.get("disease", "").strip()
    if not disease:
        return JSONResponse({"error": "Disease is required"}, status_code=400)

    prompt = SYSTEM_PROMPT + "\nDisease: " + disease

    try:
        res = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=200
        )
        res.raise_for_status()
        result = res.json()
        text = result.get("response", "")

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            m = re.search(r"{[\s\S]*}", text)
            if not m:
                raise
            parsed = json.loads(m.group())

        return parsed

    except Exception as e:
        print("API error:", e)
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/export_checklist_csv")
async def export_checklist_csv(data: dict):
    checklist = data.get("checklist")
    if not checklist:
        return JSONResponse({"error": "Checklist required"}, status_code=400)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Section", "Student Field", "Label", "Case Item", "Points", "Guidance"])

    for section in checklist.get("sections", []):
        sec_name = section.get("section_name", "")
        for row in section.get("rows", []):
            writer.writerow([
                sec_name,
                row.get("student_field", ""),
                row.get("label", ""),
                row.get("case_item", ""),
                row.get("point_value", ""),
                row.get("guidance", ""),
            ])

    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="checklist.csv"'} )

@app.post("/export_soap_csv")
async def export_soap_csv(data: dict):
    soap = data.get("soap")
    if not soap:
        return JSONResponse({"error": "SOAP required"}, status_code=400)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Section", "Content"])
    writer.writerow(["Subjective", soap.get("subjective", "")])
    writer.writerow(["Objective", soap.get("objective", "")])
    writer.writerow(["Assessment", soap.get("assessment", "")])
    writer.writerow(["Plan", soap.get("plan", "")])

    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="soap.csv"'} )
