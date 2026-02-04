import os
import shutil
import re
import fitz  # PyMuPDF
from pathlib import Path
from datetime import datetime
import json
import ctypes  # For Windows messagebox

def setup_logger():
    """Simple logger setup"""
    import logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler("msds_organizer.log", encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

logger = setup_logger()

def save_rollback_info(src, dst):
    """Save file move information for rollback"""
    try:
        # Determine rollback log location
        desktop = Path.home() / "Desktop"
        onedrive_desktop = Path.home() / "OneDrive" / "Desktop"
        
        if onedrive_desktop.exists():
            rollback_log = onedrive_desktop / "rollback_log.json"
        else:
            rollback_log = desktop / "rollback_log.json"
        
        entry = {
            "src": str(src),
            "dst": str(dst),
            "timestamp": datetime.now().isoformat()
        }
        
        # Append mode - supports multiple executions
        with open(rollback_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            
    except Exception as e:
        logger.warning(f"Failed to save rollback info: {e}")

def is_msds_document_chemical(doc):
    """
    v8 CHEMICAL VALIDATION - validates based on chemical-specific identifiers.
    This is the most reliable method using MSDS-unique characteristics.
    
    Validators:
    1. Chemical Identifiers (CAS No, Product Name, Composition)
    2. GHS System (Signal Words, H/P Codes, Pictograms)
    3. Legal Sections (1, 2, 8, 15, 16)
    4. Revision/Version Info
    5. Manufacturer/Emergency Contact
    
    Args:
        doc: fitz.Document object (opened PDF)
    
    Returns:
        bool: True if genuine MSDS document
    """
    import re
    
    try:
        # v8.2: Allow 1-page if very strong evidence
        # Some summary/simplified MSDS are 1 page
        is_single_page = len(doc) < 2
        single_page_threshold = 70  # Higher bar for 1-page docs
        
        # Get full text for analysis
        full_text = ""
        for page in doc:
            full_text += page.get_text()
        
        if len(full_text) < 100:
            return False
        
        # === EXCLUSION: Drawings/Blueprints/General Docs ===
        drawing_keywords = [
            "도면", "평면도", "입면도", "단면도", "상세도",
            "설계도", "시공도", "배치도", "구조도", "건축",
            "Drawing", "Blueprint", "Plan View", "Elevation",
            "Section", "Detail", "Layout", "Floor Plan", "Architecture"
        ]
        
        general_doc_keywords = [
            "보고서", "발표", "프레젠테이션", "회의록", "계획서",
            "Report", "Presentation", "Meeting", "Proposal", "Slide"
        ]
        
        drawing_matches = sum(1 for kw in drawing_keywords if kw in full_text)
        general_doc_matches = sum(1 for kw in general_doc_keywords if kw in full_text)
        
        if drawing_matches >= 2 or general_doc_matches >= 2:
            return False
        
        # === VALIDATOR 1: Chemical Identifiers (+25 points) ===
        chemical_id_score = 0
        
        # CAS Number: XXX-XX-X or XXXX-XX-X format
        cas_pattern = r'\b\d{2,7}-\d{2}-\d\b'
        has_cas = bool(re.search(cas_pattern, full_text))
        
        # Product/Chemical Name fields
        product_name_keywords = [
            "Product Name", "Product Identifier", "Chemical Name",
            "제품명", "화학물질명", "제품 이름", "물질명"
        ]
        has_product_name = any(kw in full_text for kw in product_name_keywords)
        
        # Composition/Ingredients fields
        composition_keywords = [
            "Composition", "Ingredients", "Components",
            "구성성분", "성분", "조성", "함유량"
        ]
        has_composition = any(kw in full_text for kw in composition_keywords)
        
        # Count chemical identifiers
        chemical_id_count = sum([has_cas, has_product_name, has_composition])
        if chemical_id_count >= 2:
            chemical_id_score = 25
        
        # === VALIDATOR 2: GHS Classification System (+30 points) ===
        ghs_score = 0
        
        # GHS Signal Words
        signal_words = ["Danger", "Warning", "위험", "경고"]
        has_signal_word = any(word in full_text for word in signal_words)
        
        # H-Codes (Hazard statements): H200-H280
        h_code_pattern = r'\bH[12]\d{2,3}\b'
        has_h_code = bool(re.search(h_code_pattern, full_text))
        
        # H-Code Text Statements (법적 매핑 문구)
        # Common hazard statement texts in case codes are missing
        h_text_patterns = [
            # Physical hazards
            "Flammable", "Explosive", "Oxidizing",
            "인화성", "폭발성", "산화성",
            # Health hazards
            "Toxic", "Harmful", "Corrosive", "Irritant", "Carcinogen",
            "독성", "유해", "부식성", "자극성", "발암",
            # Specific phrases
            "May cause fire", "May explode", "Causes serious eye damage",
            "화재 발생", "폭발 위험", "눈에 심한 손상"
        ]
        has_h_text = any(text in full_text for text in h_text_patterns)
        
        # P-Codes (Precautionary statements): P200-P280
        p_code_pattern = r'\bP[12]\d{2,3}\b'
        has_p_code = bool(re.search(p_code_pattern, full_text))
        
        # P-Code Text Statements (법적 매핑 문구)
        # Common precautionary statement texts
        p_text_patterns = [
            # Prevention
            "Keep away from", "Wear protective", "Do not eat",
            "열원 멀리", "보호장갑", "먹지 말", "착용",
            # Response
            "In case of fire", "If swallowed", "If on skin",
            "화재 시", "삼킨 경우", "피부에 묻으면",
            # Storage
            "Store in", "Keep container", "Store locked",
            "보관", "용기", "잠금",
            # Disposal
            "Dispose", "폐기"
        ]
        has_p_text = any(text in full_text for text in p_text_patterns)
        
        # Pictogram mentions
        pictogram_keywords = ["Pictogram", "그림문자", "GHS"]
        has_pictogram = any(kw in full_text for kw in pictogram_keywords)
        
        # Count GHS elements (코드 OR 문구)
        has_hazard_info = has_h_code or has_h_text
        has_precaution_info = has_p_code or has_p_text
        
        ghs_elements = [has_signal_word, has_hazard_info, has_precaution_info, has_pictogram]
        ghs_count = sum(ghs_elements)
        
        if ghs_count >= 2:
            ghs_score = 30  # Most distinctive feature!
        
        # === VALIDATOR 3: Legal Sections (+20 points) ===
        legal_section_score = 0
        
        # Critical MSDS sections (Korean & English)
        section_patterns = {
            1: ["화학제품과 회사", "Identification", "Product Identifier"],
            2: ["유해성", "위험성", "Hazard"],
            8: ["노출방지", "개인보호구", "Exposure control", "Personal protection"],
            15: ["법적 규제", "Regulatory", "Legal"],
            16: ["기타", "Other information"]
        }
        
        sections_found = 0
        for section_num, keywords in section_patterns.items():
            # Check if section number + keyword appears
            for keyword in keywords:
                pattern = f"{section_num}.*{keyword}|{keyword}.*{section_num}"
                if re.search(pattern, full_text, re.IGNORECASE):
                    sections_found += 1
                    break
        
        if sections_found >= 3:
            legal_section_score = 20
        
        # === VALIDATOR 4: Revision/Version Info (+15 points) ===
        revision_score = 0
        
        # Revision date keywords
        revision_keywords = [
            "Revision Date", "Issue Date", "Preparation Date",
            "개정일", "작성일", "발행일"
        ]
        has_revision_date = any(kw in full_text for kw in revision_keywords)
        
        # Version keywords
        version_keywords = ["Version", "Revision", "버전", "개정"]
        has_version = any(kw in full_text for kw in version_keywords)
        
        # Date patterns
        date_patterns = [
            r'\d{1,2}/\d{1,2}/\d{2,4}',  # MM/DD/YYYY
            r'\d{4}-\d{2}-\d{2}',         # YYYY-MM-DD
            r'\d{1,2}\.\d{1,2}\.\d{4}'    # DD.MM.YYYY
        ]
        has_date_format = any(re.search(pattern, full_text) for pattern in date_patterns)
        
        if (has_revision_date or has_version) and has_date_format:
            revision_score = 15
        
        # === VALIDATOR 5: Manufacturer/Emergency Contact (+10 points) ===
        manufacturer_score = 0
        
        # Manufacturer keywords
        manufacturer_keywords = [
            "Manufacturer", "Supplier", "Company", "Distributor",
            "제조자", "제조사", "공급자", "유통업체"
        ]
        has_manufacturer = any(kw in full_text for kw in manufacturer_keywords)
        
        # Emergency contact keywords
        emergency_keywords = [
            "Emergency", "24-hour", "Emergency Phone", "Emergency Contact",
            "비상연락", "긴급전화", "응급연락"
        ]
        has_emergency = any(kw in full_text for kw in emergency_keywords)
        
        if has_manufacturer and has_emergency:
            manufacturer_score = 10
        
        # === DECISION LOGIC ===
        total_score = (
            chemical_id_score +
            ghs_score +
            legal_section_score +
            revision_score +
            manufacturer_score
        )
        
        # Require 60+ points
        # Possible scenarios:
        # - CAS + GHS + Sections = 75 points → PASS
        # - Product Name + Composition + GHS + Revision = 70 points → PASS
        # - General report with "MSDS reference" = max 30-40 points → FAIL
        
        logger.debug(f"MSDS v8.2 scores: Chemical={chemical_id_score}, GHS={ghs_score}, "
                    f"Sections={legal_section_score}, Revision={revision_score}, "
                    f"Manufacturer={manufacturer_score}, Total={total_score}, "
                    f"SinglePage={is_single_page}")
        
        # v8.2: Different thresholds for single-page vs multi-page
        if is_single_page:
            # 1-page docs need stronger evidence
            return total_score >= single_page_threshold  # 70 points
        else:
            # Multi-page docs use standard threshold
            return total_score >= 60
        
    except Exception as e:
        logger.warning(f"Chemical validation failed: {e}")
        return False

def is_msds_document_structural(doc):
    """
    Legacy v7 function - kept for reference.
    v8 now uses is_msds_document_chemical() which is more accurate.
    """
    # Redirect to v8
    return is_msds_document_chemical(doc)

def is_msds_document(text):
    """
    Legacy text-only function - kept for compatibility.
    v8 uses is_msds_document_chemical() which requires document object.
    """
    # This function is now deprecated
    return False

def scan_pdfs(directories):
    """
    Recursively find all PDFs and identify MSDS documents by analyzing content.
    Returns list of tuples: (file_path, full_text) to avoid re-opening files.
    """
    msds_documents = []  # List of (Path, str) tuples
    
    # Ensure input is a list
    if isinstance(directories, (str, Path)):
        directories = [directories]
        
    for directory in directories:
        directory_path = Path(directory)
        if not directory_path.exists():
            logger.warning(f"Directory not found, skipping: {directory}")
            continue
            
        logger.info(f"Scanning directory: {directory}")
        
        try:
            # Scan ALL PDF files (no filename filter)
            for file_path in directory_path.rglob("*.pdf"):
                try:
                    # Open PDF for structural analysis
                    doc = fitz.open(file_path)
                    
                    # v7 STRUCTURAL VALIDATION (not just text)
                    if is_msds_document_structural(doc):
                        # Get full text for later processing (date extraction)
                        full_text = ""
                        for page in doc:
                            full_text += page.get_text()
                        
                        msds_documents.append((file_path, full_text))
                        logger.info(f"MSDS identified: {file_path.name}")
                    else:
                        logger.debug(f"Not MSDS, skipped: {file_path.name}")
                    
                    doc.close()
                        
                except Exception as e:
                    logger.warning(f"Could not analyze {file_path.name}: {e}")
                    
        except Exception as e:
            logger.error(f"Error scanning {directory}: {e}")
            
    logger.info(f"Found {len(msds_documents)} MSDS documents total.")
    return msds_documents

def extract_date_from_text(text):
    """
    Extracts dates from text using regex. 
    Finds ALL valid dates and returns the LATEST (most recent) one.
    This handles documents with both 'Creation Date' (old) and 'Revision Date' (new).
    """
    # Patterns for various date formats
    date_patterns = [
        # 1. Specific Labels (High Priority - helps locate dates in messy text)
        r"개정\s*일자\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"수정\s*일자\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"작성\s*일자\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"발행\s*일자\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"최종\s*확인\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"Revision\s*Date\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 
        r"Date\s*of\s*issue\s*[:]?\s*(\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2})", 

        # 2. Korean Date Format (YYYY년 MM월 DD일)
        r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일?",

        # 3. YYYY-MM-DD type (ISO) with various separators
        r"(\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})",
        
        # 4. DD/MM/YYYY type (European)
        r"(\d{1,2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{4})",
    ]
    
    found_dates = []
    
    for pattern in date_patterns:
        matches = re.finditer(pattern, text)
        for match in matches:
            groups = match.groups()
            
            try:
                y, m, d = 0, 0, 0
                
                # Case A: 1 Group (Label Patterns) -> "2021-09-15"
                if len(groups) == 1:
                    # Normalize and parse
                    date_str = groups[0].replace(' ', '').replace('.', '-').replace('/', '-')
                    try:
                        dt = datetime.strptime(date_str, "%Y-%m-%d")
                        found_dates.append(dt)
                        continue
                    except:
                        pass # Try other logic?
                
                # Case B: 3 Groups (Generic/Korean Patterns) -> (Y, M, D) or (D, M, Y)
                if len(groups) >= 3:
                    p1, p2, p3 = groups[0], groups[1], groups[2]
                    
                    # Logic to identify Year
                    if len(p1) == 4 and p1.isdigit() and int(p1) > 1900:
                        y, m, d = int(p1), int(p2), int(p3)
                    elif len(p3) == 4 and p3.isdigit() and int(p3) > 1900:
                        d, m, y = int(p1), int(p2), int(p3)
                    else:
                        continue 
                    
                    dt = datetime(y, m, d)
                    
                    # Sanity check
                    if 1990 <= dt.year <= datetime.now().year + 1:
                        found_dates.append(dt)

            except ValueError:
                continue
                
    if found_dates:
        latest_date = max(found_dates)
        return latest_date
                
    return None

def analyze_pdf(file_path):
    """Opens PDF and extracts metadata."""
    try:
        doc = fitz.open(file_path)
        text = ""
        # Read ALL pages to ensure we catch dates at the end (e.g. Section 16)
        for page in doc:
            text += page.get_text()
            
        doc.close()
        
        # Normalize whitespace: turn newlines/tabs/multi-spaces into single space
        # This helps when label is on one line and date on another (e.g. "Create Date \n 2000-01-01")
        normalized_text = re.sub(r'\s+', ' ', text)
        
        date = extract_date_from_text(normalized_text)
        return date
        
    except Exception as e:
        logger.error(f"Error reading {file_path}: {e}")
        return None

def is_outdated(date_obj):
    """Checks if the date is older than 3 years from today."""
    if not date_obj:
        return False # Cannot determine, safe to keep
    
    today = datetime.now()
    # Approximation: 365.25 * 3 = 1095.75
    delta = today - date_obj
    return delta.days > 1095

# NOTE: save_rollback_info is defined at the top of this file (lines 25-48)
# It saves to Desktop/rollback_log.json for consistency with rollback.py

if __name__ == "__main__":
    # Configuration
    USER_HOME = Path.home()
    
    # Define directories to scan
    # Smart Desktop Detection
    # If OneDrive is active, the real Desktop might be in OneDrive/Desktop
    onedrive_desktop = USER_HOME / "OneDrive" / "Desktop"
    standard_desktop = USER_HOME / "Desktop"
    
    if onedrive_desktop.exists():
        DESKTOP_PATH = onedrive_desktop
    else:
        DESKTOP_PATH = standard_desktop

    # Define directories to scan
    SOURCE_DIRS = [
        DESKTOP_PATH,
        USER_HOME / "Documents",
        USER_HOME / "Downloads",
        USER_HOME / "OneDrive", # Scan root of OneDrive too
        Path(".") # Also scan current folder
    ]
    
    # Remove duplicates and resolve paths
    try:
        # Filter existing directories
        SOURCE_DIRS = list(set([d.resolve() for d in SOURCE_DIRS if d.exists()]))
    except:
        pass

    # Output directories
    OUTDATED_DIR = DESKTOP_PATH / "기간만료_MSDS" 
    UNKNOWN_DIR = DESKTOP_PATH / "날짜확인필요_MSDS" # Quarantine for files with no readable date
    
    print("--- MSDS Expiration Checker Started ---")
    print(f"Target Output Folder (Outdated): {OUTDATED_DIR}")
    print(f"Target Output Folder (Unknown): {UNKNOWN_DIR}")
    print(f"Scanning locations: {[str(d) for d in SOURCE_DIRS]}")
    
    files = scan_pdfs(SOURCE_DIRS)
    
    if files:
        # Create output directories only if needed
        # We delay creation until we actually need to move files, 
        # but to minimize logic changes let's create objects first.
        
        # Move counters
        moved_outdated = 0
        moved_unknown = 0
        
        # Re-implement organize logic here to support 3 states: Outdated, Unknown, Safe
        outdated_path = Path(OUTDATED_DIR)
        unknown_path = Path(UNKNOWN_DIR)
        
        print(f"Checking {len(files)} files for expiration (Threshold: 3 years)...")
        
        for pdf_path, cached_text in files:  # Unpack tuple: (Path, text)
            try:
                # Use cached text with whitespace normalization
                # (No need to re-open PDF - already read in scan_pdfs)
                normalized_text = re.sub(r'\s+', ' ', cached_text)
                date = extract_date_from_text(normalized_text)
                
                # Verbose output for debugging
                if date:
                    print(f"[파일: {pdf_path.name}] → 날짜 발견: {date.strftime('%Y-%m-%d')}")
                else:
                    print(f"[파일: {pdf_path.name}] → 날짜 없음 (Unknown 폴더로)")
                
                if date:
                    if is_outdated(date):
                        # Case 1: Outdated
                        if not outdated_path.exists(): outdated_path.mkdir(parents=True, exist_ok=True)
                        dest_file = outdated_path / pdf_path.name
                        
                        # Handle duplicate filenames
                        counter = 1
                        while dest_file.exists():
                            stem = pdf_path.stem
                            suffix = pdf_path.suffix
                            dest_file = outdated_path / f"{stem}_{counter}{suffix}"
                            counter += 1
                        
                        save_rollback_info(pdf_path, dest_file)
                        shutil.move(str(pdf_path), str(dest_file))
                        print(f"[MOVED-OUTDATED] {pdf_path.name} (Date: {date.strftime('%Y-%m-%d')})")
                        moved_outdated += 1
                    else:
                        # Case 2: Safe (Recent) - Do nothing
                        print(f"[SAFE] {pdf_path.name} (Date: {date.strftime('%Y-%m-%d')})")
                        
                else:
                    # Case 3: Unknown (No date found)
                    # Instead of skipping, we move to 'Unknown' folder
                    if not unknown_path.exists(): unknown_path.mkdir(parents=True, exist_ok=True)
                    dest_file = unknown_path / pdf_path.name
                    
                    counter = 1
                    while dest_file.exists():
                        stem = pdf_path.stem
                        suffix = pdf_path.suffix
                        dest_file = unknown_path / f"{stem}_{counter}{suffix}"
                        counter += 1
                        
                    save_rollback_info(pdf_path, dest_file)
                    shutil.move(str(pdf_path), str(dest_file))
                    print(f"[MOVED-UNKNOWN] {pdf_path.name} (No detectable date found)")
                    moved_unknown += 1
                    
            except Exception as e:
                print(f"[ERROR] Possible corrupted file {pdf_path.name}: {e}")

        # Completion messagebox for visual confirmation
        total_safe = len(files) - moved_outdated - moved_unknown
        
        # Create summary message
        summary_msg = f"MSDS 정리 완료!\n\n"
        summary_msg += f"총 검사: {len(files)}개 파일\n"
        summary_msg += f"━━━━━━━━━━━━━━━\n"
        summary_msg += f"✅ 최신 파일 (유지): {total_safe}개\n"
        summary_msg += f"⚠️ 기간 만료: {moved_outdated}개\n"
        summary_msg += f"❓ 날짜 확인 필요: {moved_unknown}개\n\n"
        
        if moved_outdated > 0:
            summary_msg += f"📂 기간만료_MSDS 폴더 확인\n"
        if moved_unknown > 0:
            summary_msg += f"📂 날짜확인필요_MSDS 폴더 확인\n"
        
        # Windows messagebox (MB_OK = 0, MB_ICONINFORMATION = 64)
        ctypes.windll.user32.MessageBoxW(0, summary_msg, "MSDS 자동정리기 완료", 0x40)
        
        print("--- Check 'msds_organizer.log' for details. ---")
    else:
        print("No matching PDF files found in specified locations.")
        # Show messagebox even when no files found
        ctypes.windll.user32.MessageBoxW(0, 
            "검사할 MSDS 파일을 찾지 못했습니다.\n\n지정된 경로에 MSDS 문서가 있는지 확인해주세요.", 
            "MSDS 자동정리기", 0x30)  # 0x30 = MB_ICONWARNING
