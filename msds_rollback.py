import json
import shutil
import os
from pathlib import Path
import ctypes

def show_message(title, message, icon=0x40):
    """Display Windows messagebox"""
    ctypes.windll.user32.MessageBoxW(0, message, title, icon)

def rollback_files():
    """Restore all moved files to their original locations"""
    
    # Look for rollback log in current directory
    log_file = Path("rollback_log.json")
    
    if not log_file.exists():
        # Try Desktop as fallback
        desktop = Path.home() / "Desktop"
        log_file = desktop / "rollback_log.json"
        
        # Try OneDrive Desktop
        if not log_file.exists():
            onedrive_desktop = Path.home() / "OneDrive" / "Desktop"
            log_file = onedrive_desktop / "rollback_log.json"
    
    if not log_file.exists():
        show_message(
            "MSDS 롤백 실패",
            f"롤백 로그 파일을 찾을 수 없습니다.\n\n"
            f"찾은 위치:\n"
            f"• 현재 폴더\n"
            f"• 바탕화면\n"
            f"• OneDrive 바탕화면\n\n"
            f"MSDS 자동정리기를 먼저 실행해주세요.",
            0x30  # Warning icon
        )
        return
    
    print("=" * 50)
    print("MSDS 자동 정리기 - 롤백 프로그램")
    print("=" * 50)
    print(f"\n로그 파일 발견: {log_file}\n")
    
    # Read rollback log
    moved_files = []
    try:
        with open(log_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    entry = json.loads(line.strip())
                    moved_files.append(entry)
    except Exception as e:
        show_message(
            "MSDS 롤백 실패",
            f"로그 파일을 읽을 수 없습니다.\n\n에러: {e}",
            0x10  # Error icon
        )
        return
    
    if not moved_files:
        show_message(
            "MSDS 롤백",
            "이동된 파일이 없습니다.\n\n아직 MSDS 정리를 실행하지 않았거나,\n이미 롤백이 완료되었습니다.",
            0x40  # Info icon
        )
        return
    
    print(f"총 {len(moved_files)}개의 이동 기록 발견\n")
    print("파일 복구 중...\n")
    
    success_count = 0
    fail_count = 0
    error_messages = []
    
    for entry in moved_files:
        src = entry.get("src")  # Original location
        dst = entry.get("dst")  # Current location (moved)
        
        try:
            dst_path = Path(dst)
            src_path = Path(src)
            
            if dst_path.exists():
                # Ensure original directory exists
                src_path.parent.mkdir(parents=True, exist_ok=True)
                
                # Move back
                shutil.move(str(dst_path), str(src_path))
                print(f"✅ 복구: {dst_path.name}")
                success_count += 1
            else:
                print(f"⚠️  파일 없음: {dst_path.name}")
                fail_count += 1
                
        except Exception as e:
            print(f"❌ 실패: {dst_path.name} - {e}")
            error_messages.append(f"{dst_path.name}: {e}")
            fail_count += 1
    
    
    # CRITICAL: Never delete rollback log! Just rename it to mark as processed.
    # This ensures we can always recover even if something goes wrong.
    if success_count > 0:
        try:
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            # Rename instead of delete - keeps history forever
            processed_name = log_file.parent / f"rollback_log_processed_{timestamp}.json"
            log_file.rename(processed_name)
            print(f"\n✅ 롤백 로그 처리됨: {processed_name.name}")
            print(f"   (원본은 삭제되지 않고 이름만 변경됨)")
        except Exception as e:
            print(f"⚠️  로그 이름 변경 실패 (무시): {e}")
    
    # Show completion message
    result_msg = f"롤백 완료!\n\n"
    result_msg += f"✅ 복구 성공: {success_count}개\n"
    
    if fail_count > 0:
        result_msg += f"❌ 복구 실패: {fail_count}개\n\n"
        if error_messages:
            result_msg += "실패 원인:\n" + "\n".join(error_messages[:3])
    
    show_message("MSDS 롤백 완료", result_msg, 0x40)
    
    print("\n" + "=" * 50)
    print(f"복구 완료: {success_count}개")
    print(f"복구 실패: {fail_count}개")
    print("=" * 50)

if __name__ == "__main__":
    try:
        rollback_files()
    except Exception as e:
        show_message(
            "MSDS 롤백 오류",
            f"예상치 못한 오류가 발생했습니다.\n\n{e}",
            0x10
        )
