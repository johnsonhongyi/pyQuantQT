import multiprocessing as mp
import time
import logging

def run_fetcher(shared_dict, queue, flag, log_level_var, detect_support_var):
    """
    Independent entry point for the data fetcher process.
    Prevents re-importing UI code on Windows.
    """
    from data_utils import fetch_and_process
    
    # Common settings
    marketInit = "all"
    marketblk = "boll"
    duration_sleep_time = 5
    
    try:
        fetch_and_process(
            shared_dict=shared_dict,
            queue=queue,
            flag=flag,
            log_level=log_level_var,
            detect_calc_support_var=detect_support_var,
            marketInit=marketInit,
            marketblk=marketblk,
            duration_sleep_time=duration_sleep_time,
            blkname="061.blk"
        )
    except Exception as e:
        print(f"BACKGROUND PROCESS FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
