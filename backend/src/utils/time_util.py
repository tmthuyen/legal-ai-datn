# đo thòi gian thực thi từ lúc bắt đầu đền kết thưc
import re
import time

from src.utils.logger import setup_logger

logger = setup_logger(name="LegalAI")


class TimeUtil:
    @staticmethod
    def start_time(func_name: str):
        """
        Bắt đầu đo thời gian thực thi của một hàm.

        Args:
            func_name (str): Tên của hàm cần đo thời gian.

        Returns:
            float: Thời gian bắt đầu.
        """

        start_time = time.perf_counter()

        logger.info(f"Running {func_name}...")
        return start_time

    @staticmethod
    def end_time(func_name: str, start_time: float):
        """
        Kết thúc đo thời gian thực thi của một hàm.

        Args:
            func_name (str): Tên của hàm cần đo thời gian.
            start_time (float): Thời gian bắt đầu.

        Returns:
            float: Thời gian đã trôi qua.
        """

        end_time = time.perf_counter()
        elapsed_time = end_time - start_time

        logger.info(f"{func_name} completed in {elapsed_time:.3f} seconds.")

        return elapsed_time
