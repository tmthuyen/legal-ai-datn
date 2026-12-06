"""Sinh dữ liệu tổng hợp với LLM
- Sinh legal qa từ relevant_laws được chọn
- Sinh dữ liệu fact_extraction từ legal qa
- Sinh dữ liệu legal qa có rules, facts, verification
- Sinh và đánh giá dữ liệu hard negative mining giúp kiểm chứng chất lượng retrieval và xem khả năng nhận biết của LLM
"""
