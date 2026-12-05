from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from backend.config import MAX_UPLOAD_BYTES, UPLOAD_DIR

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}
IMAGE_MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
MATERIAL_MEDIA_TYPES = {
    **IMAGE_MEDIA_TYPES,
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
}


def material_media_type(filename: str, declared_type: str | None = None) -> str:
    extension = Path(filename).suffix.lower()
    return MATERIAL_MEDIA_TYPES.get(extension, declared_type or "application/octet-stream")


async def read_material(file: UploadFile) -> tuple[bytes, str, str]:
    original_name = Path(file.filename or "").name.strip()
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS and extension not in IMAGE_MEDIA_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Upload a PDF, DOCX, TXT, Markdown, JPEG, PNG, or WEBP study resource.",
        )
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The uploaded file is too large.")

    try:
        if extension in {".txt", ".md"}:
            extracted = content.decode("utf-8-sig").strip()
        elif extension == ".pdf":
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted:
                raise HTTPException(
                    status_code=422,
                    detail="Password-protected PDFs are not supported.",
                )
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        elif extension == ".docx":
            with ZipFile(BytesIO(content)) as archive:
                document_xml = archive.read("word/document.xml")
            root = ElementTree.fromstring(document_xml)
            paragraph_tag = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
            text_tag = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
            paragraphs = [
                "".join(node.text or "" for node in paragraph.iter(text_tag))
                for paragraph in root.iter(paragraph_tag)
            ]
            extracted = "\n".join(text for text in paragraphs if text).strip()
        else:
            media_type = IMAGE_MEDIA_TYPES[extension]
            valid_signature = (
                (extension in {".jpg", ".jpeg"} and content.startswith(b"\xff\xd8\xff"))
                or (extension == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
                or (
                    extension == ".webp"
                    and len(content) >= 12
                    and content[:4] == b"RIFF"
                    and content[8:12] == b"WEBP"
                )
            )
            if not valid_signature:
                raise HTTPException(
                    status_code=422,
                    detail=f"The uploaded file is not a valid {media_type} image.",
                )
            extracted = ""
    except UnicodeDecodeError as error:
        raise HTTPException(
            status_code=422, detail="Text files must use UTF-8 encoding."
        ) from error
    except (
        BadZipFile,
        KeyError,
        ElementTree.ParseError,
        PdfReadError,
        ValueError,
        OSError,
    ) as error:
        raise HTTPException(
            status_code=422, detail="The uploaded document could not be read."
        ) from error

    if not extracted and extension not in IMAGE_MEDIA_TYPES and extension != ".pdf":
        raise HTTPException(
            status_code=422,
            detail="No readable text was found in the uploaded file.",
        )
    return content, original_name, extracted[:500_000]


def store_material(user_id: str, material_id: str, original_name: str, content: bytes) -> Path:
    destination_dir = UPLOAD_DIR / user_id
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{material_id}{Path(original_name).suffix.lower()}"
    destination.write_bytes(content)
    return destination


def store_classroom_material(
    classroom_id: str, resource_id: str, original_name: str, content: bytes
) -> Path:
    destination_dir = UPLOAD_DIR / "classrooms" / classroom_id
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{resource_id}{Path(original_name).suffix.lower()}"
    destination.write_bytes(content)
    return destination
