import os
import zipfile
import shutil
import time

def test_extraction(file_path):
    print(f"Testing extraction for: {file_path}")
    if not os.path.exists(file_path):
        print("File does not exist.")
        return

    if zipfile.is_zipfile(file_path):
        print(f"  [Info] ZIP wrapping detected, extracting...")
        filename = os.path.basename(file_path)
        output_dir = os.path.dirname(file_path)
        temp_extract_dir = os.path.join(output_dir, "test_extract_temp")
        os.makedirs(temp_extract_dir, exist_ok=True)
        
        try:
            with zipfile.ZipFile(file_path, 'r') as zip_ref:
                zip_ref.extractall(temp_extract_dir)
            
            extracted_files = []
            for root, dirs, files in os.walk(temp_extract_dir):
                for f in files:
                    extracted_files.append(os.path.join(root, f))
            
            if extracted_files:
                best_match = extracted_files[0]
                for f in extracted_files:
                    if os.path.basename(f) == filename:
                        best_match = f
                        break
                
                # In real script we overwrite, here we'll just report
                print(f"  [Success] Would extract {os.path.basename(best_match)} and replace original.")
                return True
            else:
                print("  [Error] ZIP was empty.")
        finally:
            if os.path.exists(temp_extract_dir):
                shutil.rmtree(temp_extract_dir)
    else:
        print("  [Info] File is not a ZIP archive. Header likely already correct or not wrapped.")
    return False

# Test on one of the existing files
test_file = r"c:\Users\Anuj\ViewMyRecords\migration-prototype\vmr_downloads\HR\Live Employee\1997\11_Nov\E TAMILSELVEN (13356)\internal Use\Sahil_Jadhav_Resume (6).pdf"
test_extraction(test_file)
