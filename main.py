print("New code loaded: main.py", flush=True)

from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel
from typing import Optional
import pdfplumber
import re
import io
from datetime import datetime
import json

app = FastAPI(title="AI Resume Parser")


# -------------------- RESPONSE MODEL --------------------
class ResumeResponse(BaseModel):
    name: Optional[str] = None
    designation: Optional[str] = None
    dob: Optional[str] = None
    phoneNumber: Optional[str] = None
    email: Optional[str] = None
    github: Optional[str] = None
    linkedin: Optional[str] = None
    summary: Optional[str] = None
    skills: Optional[str] = None  # JSON string as required


@app.get("/")
def home():
    return {"message": "AI Resume Parser Running"}


# -------------------- HELPER FUNCTIONS --------------------

def extract_name(lines):
    blocked_words = [
        "career", "objective", "experience", "education",
        "skills", "profile", "summary", "contact",
        "address", "phone", "email"
    ]

    job_words = [
        "manager", "engineer", "developer", "consultant",
        "analyst", "intern", "designer", "administrator",
        "architect", "officer", "specialist"
    ]

    for line in lines[:10]:
        clean_line = re.sub(r'[^A-Za-z\s]', '', line).strip()

        if not clean_line:
            continue
        if any(word in clean_line.lower() for word in blocked_words):
            continue
        if any(word in clean_line.lower() for word in job_words):
            continue

        words = clean_line.split()
        if 2 <= len(words) <= 3:
            return " ".join(words).title()

    return None


def extract_designation(lines):
    job_words = [
        "software engineer", "developer", "data scientist",
        "marketing manager", "business analyst", "consultant",
        "intern", "designer", "project manager", "specialist",
        "tester", "administrator", "architect"
    ]

    for line in lines[:20]:
        for job in job_words:
            if job in line.lower():
                return line.strip().title()
    return None


def extract_email(text, pdf):
    """
    Extract email from:
    1. mailto hyperlinks in the PDF
    2. annotations
    3. fallback regex from text
    """

    # --- 1. Check hyperlinks and annotations for mailto ---
    for page in pdf.pages:
        # Hyperlinks
        if page.hyperlinks:
            for link in page.hyperlinks:
                uri = link.get("uri")
                if uri and uri.lower().startswith("mailto:"):
                    return uri.replace("mailto:", "").strip()

        # Annotations
        if page.annots:
            for annot in page.annots:
                if isinstance(annot, dict):
                    uri = annot.get("uri")
                    if uri and uri.lower().startswith("mailto:"):
                        return uri.replace("mailto:", "").strip()

    # --- 2. Fallback: Regex extraction from text ---
    clean_text = re.sub(r"\s*@\s*", "@", text)
    match = re.search(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        clean_text
    )
    return match.group(0) if match else None


def extract_phone(text):
    phone_candidates = re.findall(
        r"\+?\d[\d\s\-\(\)]{8,}\d",
        text
    )
    for candidate in phone_candidates:
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return digits[-10:]  # Keep last 10 digits
    return None


def extract_dob(text):
    dob_patterns = [
        (r"\b\d{4}-\d{2}-\d{2}\b", "%Y-%m-%d"),
        (r"\b\d{2}-\d{2}-\d{4}\b", "%d-%m-%Y"),
        (r"\b\d{2}/\d{2}/\d{4}\b", "%d/%m/%Y"),
        (r"\b\d{2}\s+[A-Za-z]{3,9}\s+\d{4}\b", "%d %B %Y"),
    ]

    for pattern, fmt in dob_patterns:
        match = re.search(pattern, text)
        if match:
            try:
                return datetime.strptime(match.group(0), fmt).strftime("%Y-%m-%d")
            except Exception:
                return match.group(0)
    return None


def extract_links(text, pdf):
    linkedin = None
    github = None

    # Regex fallback
    linkedin_match = re.search(
        r"(https?://)?(www\.)?linkedin\.com/[A-Za-z0-9_/\-]+",
        text,
        re.IGNORECASE
    )
    github_match = re.search(
        r"(https?://)?(www\.)?github\.com/[A-Za-z0-9_\-]+",
        text,
        re.IGNORECASE
    )

    if linkedin_match:
        linkedin = linkedin_match.group(0)
    if github_match:
        github = github_match.group(0)

    # Hyperlinks in PDF
    for page in pdf.pages:
        if page.hyperlinks:
            for link in page.hyperlinks:
                uri = link.get("uri")
                if uri:
                    if "linkedin.com" in uri.lower():
                        linkedin = uri
                    if "github.com" in uri.lower():
                        github = uri

    return linkedin, github




def extract_summary(lines):
    summary_keywords = [
        "career objective", "summary",
        "professional summary", "profile"
    ]

    summary_start = -1

    # 🔹 Find where summary starts
    for i, line in enumerate(lines):
        if any(keyword in line.lower() for keyword in summary_keywords):
            summary_start = i
            break

    if summary_start == -1:
        return None

    summary_lines = []

    # 🔹 Collect EVERYTHING after summary until a BIG section appears
    for j in range(summary_start + 1, len(lines)):
        line = lines[j].strip()

        # ✅ Skip empty lines
        if not line:
            continue

        # ✅ Stop only if it's clearly a NEW SECTION (ALL CAPS or short heading)
        if (
            line.isupper() and len(line.split()) <= 3
        ):
            break

        summary_lines.append(line)

    # 🔹 Join full summary
    summary = " ".join(summary_lines)
    summary = re.sub(r'\s+', ' ', summary).strip()

    return summary if summary else None


def extract_skills(text):
    skill_keywords = [
        "java", "python", "c", "c++", "javascript",
        "html", "css", "react", "sql", "mysql",
        "machine learning", "ai", "data science"
    ]

    found_skills = []
    text_lower = text.lower()

    for skill in skill_keywords:
        if skill in text_lower:
            found_skills.append({
                "name": skill.title(),
                "skill set": "Technical"
            })

    if not found_skills:
        found_skills.append({"name": "", "skill set": ""})

    return json.dumps(found_skills)


# -------------------- UPLOAD ENDPOINT --------------------
@app.post("/upload", response_model=ResumeResponse)
async def upload_file(resume: UploadFile = File(...)):
    try:
        if not resume.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are supported")

        content = await resume.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file uploaded")

        text = ""
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"

            linkedin, github = extract_links(text, pdf)
            email = extract_email(text, pdf)  # ✅ Corrected call

        lines = [line.strip() for line in text.split("\n") if line.strip()]

        response = ResumeResponse(
            name=extract_name(lines),
            designation=extract_designation(lines),
            dob=extract_dob(text),
            phoneNumber=extract_phone(text),
            email=email,
            github=github,
            linkedin=linkedin,
            summary=extract_summary(lines),
            skills=extract_skills(text)
        )

        return response

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))