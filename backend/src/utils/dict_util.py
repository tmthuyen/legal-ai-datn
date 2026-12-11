class DictUtil:
    # check required keys in dict
    @staticmethod
    def check_required_keys(data: dict, required_keys: list[str]) -> bool:
        """Kiểm tra xem dict có đủ các key cần thiết hay không"""
        if not isinstance(data, dict):
            return False
        for key in required_keys:
            if key not in data:
                return False
        return True

    # check required keys và các key của key con trong 1 dict
    @staticmethod
    def check_required_keys_with_nested(
        data: dict, required_keys: list[str], nested_keys: dict[str, list[str]]
    ) -> bool:
        if not isinstance(data, dict):
            return False
        if not DictUtil.check_required_keys(data, required_keys):
            return False
        for key, sub_keys in nested_keys.items():
            if key in data and isinstance(data[key], dict):
                if not DictUtil.check_required_keys(data[key], sub_keys):
                    return False
        return True
