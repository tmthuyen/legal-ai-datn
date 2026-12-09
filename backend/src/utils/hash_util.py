"""Hash Util
- Tạo các hash từ các chuỗi đầu vào, sử dụng thuật toán băm SHA-256.

"""

import hashlib


class HashUtil:

    @staticmethod
    def generate_sha256_hash(input: str) -> str:
        """Generate SHA-256 hash for the given input string.

        Args:
            input (str): The input string to hash.

        Returns:
            str: The SHA-256 hash of the input string.
        """

        sha256_hash = hashlib.sha256()
        sha256_hash.update(input.encode("utf-8"))
        return sha256_hash.hexdigest()
