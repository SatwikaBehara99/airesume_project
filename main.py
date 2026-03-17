from fastapi import FastAPI, UploadFile, File
import pdfplumber
import re
import io

app = FastAPI()


@app.get("/")
def home():
    return {"message": "AI Resume Parser Running"}


@app.post("/upload")
async def upload_file(resume: UploadFile = File(...)):

    try:
        content = await resume.read()

        if not content:
            return {"error": "Empty file uploaded"}

        text = ""
        linkedin = None
        github = None

        # -------- OPEN PDF --------
        with pdfplumber.open(io.BytesIO(content)) as pdf:

            for page in pdf.pages:

                page_text = page.extract_text(x_tolerance=2, y_tolerance=2)
                if page_text:
                    text += page_text + "\n"

                # -------- Extract hyperlinks --------
                if page.hyperlinks:
                    for link in page.hyperlinks:

                        uri = link.get("uri")

                        if uri:
                            if "linkedin.com" in uri.lower():
                                linkedin = uri

                            if "github.com" in uri.lower():
                                github = uri

                # -------- Extract annotations --------
                if page.annots:
                    for annot in page.annots:

                        uri = annot.get("uri")

                        if uri:
                            if "linkedin.com" in uri.lower():
                                linkedin = uri

                            if "github.com" in uri.lower():
                                github = uri

        # -------- CLEAN TEXT --------
        lines = [line.strip() for line in text.split("\n") if line.strip()]

        # -------- NAME DETECTION --------
        name = None

        blocked_words = [
            "career","objective","experience","education",
            "skills","profile","summary","contact",
            "address","phone","email"
        ]

        job_words = [
            "manager","engineer","developer","consultant",
            "analyst","intern","designer","administrator",
            "architect","officer"
        ]

        for line in lines[:15]:

            clean = line.strip()

            if any(char.isdigit() for char in clean):
                continue

            if any(word in clean.lower() for word in blocked_words):
                continue

            if any(word in clean.lower() for word in job_words):
                continue

            words = clean.split()

            if 1 <= len(words) <= 4 and clean.replace(" ", "").isalpha():
                name = clean
                break

        # -------- EMAIL --------
        clean_text = re.sub(r"\s*@\s*", "@", text)

        email_match = re.search(
            r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
            clean_text
        )

        email = email_match.group(0) if email_match else None

        # -------- PHONE --------
        phone = None

        phone_candidates = re.findall(
            r"\+?\d[\d\s\-\(\)]{8,}\d",
            text
        )

        for candidate in phone_candidates:

            digits = re.sub(r"\D", "", candidate)

            if len(digits) >= 10:
                phone = digits[-10:]
                break

        # -------- LINKEDIN FALLBACK --------
        if not linkedin:

            linkedin_match = re.search(
                r"(https?://)?(www\.)?linkedin\.com/[A-Za-z0-9_/\-]+",
                text,
                re.IGNORECASE
            )

            if linkedin_match:
                linkedin = linkedin_match.group(0)

        # -------- GITHUB FALLBACK --------
        if not github:

            github_match = re.search(
                r"(https?://)?(www\.)?github\.com/[A-Za-z0-9_-]+",
                text,
                re.IGNORECASE
            )

            if github_match:
                github = github_match.group(0)

        # -------- SUMMARY --------
        summary = None

        summary_keywords = [
            "career objective",
            "summary",
            "professional summary",
            "profile"
        ]

        stop_words = [
            "skills",
            "education",
            "projects",
            "experience"
        ]

        for i, line in enumerate(lines):

            if any(keyword in line.lower() for keyword in summary_keywords):

                summary_lines = []

                for j in range(i + 1, len(lines)):

                    if any(stop in lines[j].lower() for stop in stop_words):
                        break

                    summary_lines.append(lines[j])

                summary = " ".join(summary_lines)

                # Fix merged words like ComputerScience
                summary = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', summary)

                # Remove extra spaces
                summary = re.sub(r'\s+', ' ', summary).strip()

                break

        # -------- EDUCATION --------
        education = []

        education_keywords = [
            "university","college","school",
            "bachelor","master","mba",
            "phd","b.tech","m.tech","degree"
        ]

        for line in lines:

            if any(word in line.lower() for word in education_keywords):
                education.append(line)

        # -------- FINAL RESPONSE --------
        return {
            "name": name,
            "email": email,
            "phone": phone,
            "linkedin": linkedin,
            "github": github,
            "summary": summary,
            "education": education
        }

    except Exception as e:
        return {"error": str(e)}