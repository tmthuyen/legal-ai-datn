# đo thòi gian thực thi từ lúc bắt đầu đền kết thưc
import re
import time

from src.utils.logger import setup_logger

logger = setup_logger(name="LegalAI")


class TimeUtil:
    @staticmethod
    def start_time(func_name: str):
        """ """

        start_time = time.time()

        logger.info(f"Running {func_name}...")
        return start_time

    @staticmethod
    def end_time(func_name: str, start_time: float):
        """ """

        end_time = time.time()
        elapsed_time = end_time - start_time
        logger.info(f"{func_name} completed in {elapsed_time:.2f} seconds.")

        return elapsed_time
