import os
import json
import logging
import argparse
import re
import time
from datetime import datetime
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# Configuration
load_dotenv()
VMR_LOGIN_URL = "https://vmrdev.com/vmr/main.do#"
VMR_CORPORATE_ID = os.getenv("VMW_CORPORATE_USERID")
VMR_USERNAME = os.getenv("VRM_USER_NAME")
VMR_PASSWORD = os.getenv("VMR_USER_PASSWORD")

# Directories
RESTRUCTURED_ROOT = "restructured_output"
METADATA_DIR = r"vmr_downloads\_metadata"
LOG_FILE = "playwright_actions.log"

# Retry Configuration
MAX_RETRIES = 3
RETRY_DELAY = 3000
NAVIGATION_TIMEOUT = 30000
GRID_LOAD_TIMEOUT = 20000
FILE_WAIT_TIMEOUT = 5000

# Setup Logging
logger = logging.getLogger("VMR_Indexer")
logger.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s | %(levelname)s | %(message)s')

ch = logging.StreamHandler()
ch.setFormatter(formatter)
logger.addHandler(ch)

fh = logging.FileHandler(LOG_FILE)
fh.setFormatter(formatter)
logger.addHandler(fh)

def get_metadata(filename):
    """Find and load metadata JSON for a given filename."""
    if not isinstance(filename, str): return None
    for meta_file in os.listdir(METADATA_DIR):
        if meta_file.endswith(".json") and filename in meta_file:
            path = os.path.join(METADATA_DIR, meta_file)
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
    return None

def handle_session_conflict(page_obj):
    """Handles 'Already logged in' / 'Login Here' popups."""
    try:
        login_here_btn = page_obj.locator("text='Login Here'").or_(
            page_obj.locator("a:has-text('Login Here')")
        )
        if login_here_btn.count() > 0:
            logger.warning("[Session Conflict] Clearing conflict...")
            login_here_btn.first.click(force=True)
            page_obj.wait_for_load_state("networkidle", timeout=15000)
            page_obj.wait_for_timeout(3000)
            return True
    except: pass
    return False

def clear_overlays(page_obj):
    """Hide blocking VMR UI overlays via JavaScript."""
    try:
        page_obj.evaluate("""() => {
            ['#upload-folder-overlay', '.modal-backdrop', '.fade.in', '#preact-border-shadow-host'].forEach(sel => {
                const el = document.querySelector(sel);
                if (el) el.style.display = 'none';
            });
        }""")
    except: pass

def wait_for_grid(page_obj, timeout=GRID_LOAD_TIMEOUT):
    """Waits for the VMR grid to load with items (Ported Logic)."""
    try:
        page_obj.wait_for_selector("span.mail-sender", timeout=timeout, state="visible")
        page_obj.wait_for_timeout(1500)
        return page_obj.locator("span.mail-sender").count() > 0
    except: return False

def click_folder(page_obj, folder_name):
    """Clicks a folder with robust selectors and overlay handling (Ported logic)."""
    handle_session_conflict(page_obj)
    clear_overlays(page_obj)
    
    strategies = [
        page_obj.locator("span.mail-sender").get_by_text(folder_name, exact=True),
        page_obj.locator(f"span.mail-sender:text-is('{folder_name}')"),
        page_obj.locator("span.mail-sender").filter(has_text=folder_name),
        page_obj.locator("a, span").get_by_text(folder_name, exact=True)
    ]
    
    folder_locator = None
    for strategy in strategies:
        try:
            if strategy.count() > 0:
                folder_locator = strategy.first
                break
        except: continue
    
    if not folder_locator:
        raise Exception(f"Folder not found: {folder_name}")
    
    logger.info(f"Clicking folder: {folder_name}")
    folder_locator.click(force=True)
    page_obj.wait_for_load_state("networkidle")
    page_obj.wait_for_timeout(2000)
    wait_for_grid(page_obj)
    return True

def reset_to_root(page_obj):
    """Forces the VMR UI back to the root level dashboard using the sidebar."""
    logger.info("Resetting navigation via 'My Records' sidebar...")
    try:
        # CLICKING THE SIDEBAR IS THE ONLY WAY TO CLEAR SPA STATE
        sidebar_btn = page_obj.locator("a:has-text('My Records'), li.active a:has-text('My Records')").first
        if sidebar_btn.count() > 0:
            sidebar_btn.click(force=True)
        else:
            # Fallback to Logo click
            logo = page_obj.locator("img[src*='logo'], a.navbar-brand").first
            if logo.is_visible(): logo.click(force=True)
        
        page_obj.wait_for_load_state("networkidle")
        page_obj.wait_for_timeout(3000)
        
        # Hard re-nav if sidebar didn't respond
        if not wait_for_grid(page_obj, timeout=5000):
            page_obj.goto(VMR_LOGIN_URL, wait_until="domcontentloaded")
            page_obj.wait_for_timeout(3000)
            
        handle_session_conflict(page_obj)
        clear_overlays(page_obj)
        return wait_for_grid(page_obj)
    except Exception as e:
        logger.warning(f"Reset failed: {e}")
        return False

def navigate_to_path(page_obj, path_list):
    """Navigate to a specific path from root with enhanced subfolder drilling."""
    logger.info(f"Navigating to: {' > '.join(path_list)}")
    
    if not reset_to_root(page_obj):
        raise Exception("Failed to reset to root grid")
    
    for folder_name in path_list:
        click_folder(page_obj, folder_name)
    
    page_obj.wait_for_timeout(FILE_WAIT_TIMEOUT)
    return True

def login_to_vmr(page_obj):
    """Robust login with session conflict handling (Ported)."""
    logger.info(f"Navigating to login page: {VMR_LOGIN_URL}")
    for attempt in range(MAX_RETRIES):
        try:
            page_obj.goto(VMR_LOGIN_URL, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT)
            page_obj.wait_for_timeout(2000)
            if "main.do" in page_obj.url and page_obj.locator("a#addFolder-link").is_visible():
                return True
            
            logger.info(f"Login Attempt {attempt + 1}...")
            page_obj.fill("input[name='corpName']", VMR_CORPORATE_ID)
            page_obj.fill("input[name='corpEmailID']", VMR_USERNAME)
            page_obj.fill("input[name='corpPassword']", VMR_PASSWORD)
            
            submit_btn = page_obj.locator("button[type='submit'], input[type='submit'], button:has-text('Sign In')")
            if submit_btn.count() > 0: submit_btn.first.click(force=True)
            else: page_obj.press("input[name='corpPassword']", "Enter")
            
            page_obj.wait_for_timeout(5000)
            handle_session_conflict(page_obj)
            
            if wait_for_grid(page_obj):
                 logger.info("Login successful!")
                 return True
        except Exception as e:
            logger.error(f"Login failed: {e}")
            page_obj.wait_for_timeout(RETRY_DELAY)
    return False

def automate_indexing(dry_run=False, headless=True):
    with sync_playwright() as p:
        logger.info(f"Starting VMR Indexing (Dry Run: {dry_run}, Headless: {headless})...")
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = context.new_page()

        try:
            if not login_to_vmr(page): return

            # Discovery
            folder_groups = {}
            for root, dirs, files in os.walk(RESTRUCTURED_ROOT):
                rel_dir = os.path.relpath(root, RESTRUCTURED_ROOT)
                valid_files = [f for f in files if not f.endswith((".json", ".csv", ".xlsx", ".xslx", ".xls")) and not f.startswith("~$")]
                if valid_files: folder_groups[rel_dir] = valid_files

            logger.info(f"Found {len(folder_groups)} folders.")

            for rel_path, filenames in folder_groups.items():
                logger.info(f"--- Processing Folder: {rel_path} ---")
                
                path_to_navigate = ["Group or Department_structured"]
                if rel_path != ".":
                    path_to_navigate.extend(rel_path.split(os.sep))
                
                if not navigate_to_path(page, path_to_navigate):
                    logger.error(f"Skipping folder {rel_path}: Navigation failed.")
                    continue

                for filename in filenames:
                    logger.info(f"Checking file: {filename}")
                    meta = get_metadata(filename)
                    if not meta: continue

                    file_span = page.locator("span.mail-sender").filter(has_text=filename)
                    if file_span.count() == 0:
                        logger.warning(f"File '{filename}' NOT in grid.")
                        continue
                    
                    if dry_run: continue

                    # Trigger Indexing (Ported strategy)
                    row = file_span.first.locator("xpath=ancestor::tr")
                    info_anchor = row.locator("a[onclick*='showRecordIndexingView']")
                    if info_anchor.count() == 0:
                        info_anchor = file_span.first.locator("xpath=ancestor::li").locator("a[onclick*='showRecordIndexingView']")

                    if info_anchor.count() > 0:
                        info_anchor.first.click(force=True)
                        page.wait_for_selector("#indexingDiv2", timeout=15000)
                    else:
                        logger.error(f"Index button MISSING for {filename}")
                        continue

                    # Fill Form
                    fields = {
                        "Classification": ("select#fileContentType", meta.get("Classification")),
                        "Quick Reference": ("input#vmr_quickref", meta.get("Quick Reference")),
                        "Document Date": ("input#vmr_docdate", meta.get("Document Date")),
                        "Remarks": ("input#vmr_remarks", meta.get("Remarks")),
                        "Keywords": ("input#vmr_keywords", meta.get("Keywords")),
                        "Offsite Location": ("input#vmr_geotag", meta.get("Offsite Location")),
                        "On-Premises Location": ("input#vmr_offpremise", meta.get("On-Premises Location")),
                    }

                    if fields["Classification"][1]:
                        page.select_option(fields["Classification"][0], label=fields["Classification"][1])
                        page.wait_for_timeout(1500)

                    sub_type_val = meta.get("Document Sub Type")
                    if sub_type_val:
                        sub_type_sel = "select[id$='dropdown']:visible"
                        if page.locator(sub_type_sel).is_visible():
                            page.select_option(sub_type_sel, label=sub_type_val)

                    for name, (sel, val) in fields.items():
                        if name == "Classification" or not val: continue
                        if page.locator(sel).is_visible():
                            if sel.startswith("select"): page.select_option(sel, label=str(val))
                            else: page.fill(sel, str(val))

                    if meta.get("Lifespan"): page.select_option("select#vmr_doclifespan", label=str(meta.get("Lifespan")))
                    if meta.get("Category"): page.select_option("select#vmr_category", label=meta.get("Category"))

                    logger.info(f"Saving: {filename}")
                    page.click("button#property_save", force=True)
                    page.wait_for_load_state("networkidle")
                    logger.info(f"SUCCESS indexed: {filename}.")
                    page.wait_for_timeout(2000)

            logger.info("Automation run finished.")
        except Exception as e: logger.error(f"Error: {e}", exc_info=True)
        finally: browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-headless", action="store_false", dest="headless")
    parser.set_defaults(headless=True)
    args = parser.parse_args()
    automate_indexing(dry_run=args.dry_run, headless=args.headless)
