from src.utils.dict_util import DictUtil
from src.utils.logger import setup_logger

logger = setup_logger(name="RetrievalUtil")


class RetrievalUtil:

    @staticmethod
    def is_descendant_relationship(relationship: dict) -> bool:
        """
        Kiểm tra xem relationship có phải là quan hệ cha-con (descendant) hay không
        """
        return (
            relationship.get("relation_type") == "CONTAINS"
            and relationship.get("direction") == "OUTGOING"
        )

    @staticmethod
    def add_descendents(relevant_laws: list[dict]) -> list[dict]:
        """
        Thêm descentdents vào relevant_laws
        """

        """
        {
          "relation_type": "CONTAINS",
          "direction": "OUTGOING",
          "related_node": {
            "number": 2,
            "parent_id": "BLDS_2015_D4",
            "text": "Luật khác có liên quan điều chỉnh quan hệ dân sự trong các lĩnh vực cụ thể không được trái với các nguyên tắc cơ bản của pháp luật dân sự quy định tại Điều 3 của Bộ luật này.",
            "document_id": "BLDS_2015",
            "node_id": "BLDS_2015_D4_K2",
            "labels": [
              "LegalNode",
              "Clause"
            ],
            "depth": 1,
            "citation": "Khoản 2 Điều 4 Chương I Phần thứ nhất của Bộ luật Dân sự 2015"
          }
        },
        """

        for law in relevant_laws:
            relationships: list[dict] = law.get("relationships", [])
            descendants = []
            for rel in relationships:
                if RetrievalUtil.is_descendant_relationship(rel):
                    related_node = rel.get("related_node", {})
                    descendants.append(
                        {
                            **related_node,
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                        }
                    )
            law["descendants"] = descendants

        return relevant_laws

    # Thêm key flatten_with_descendants vào laws
    @staticmethod
    def flatten_with_descendants(relevant_laws: list[dict]) -> list[dict]:
        """
        Flatten relevant_laws với descendants
        """
        flattened_laws = []
        for law in relevant_laws:
            flattened_laws.append(
                {
                    **law,
                    "content": law.get("full_text") or law.get("text"),
                }
            )
            relationships: list[dict] = law.get("relationships", [])

            for rel in relationships:
                if RetrievalUtil.is_descendant_relationship(rel):
                    related_node = rel.get("related_node", {})
                    flattened_laws.append(
                        {
                            **related_node,
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                        }
                    )

        logger.info(
            f"Flattened relevant laws length={len(relevant_laws)} with descendants, total flattened count: {len(flattened_laws)}"
        )

        return flattened_laws

    @staticmethod
    def format_relevant_laws(
        relevant_laws: list[dict],
        required_keys: list[str] = [
            "node_id",
            "citation",
            "full_text",
            "document_id",
            "rank",
        ],
    ) -> list[dict]:
        """Lọc và định dạng relevant_laws theo các key cần thiết
        full_text -> content

        Kiểm tra các relationship nếu là điều khoản điểm thì flat
        Nếu là tham chiếu, sửa đổi cũng phải flat
        """

        logger.info(f"Formatting relevant laws, total count: {len(relevant_laws)}")

        formatted_laws = []

        citation_id_counter = 1

        for law in relevant_laws:
            if not DictUtil.check_required_keys(data=law, required_keys=required_keys):
                logger.warning(f"Law missing required keys: {law}")
                continue

            # Đổi tên key full_text thành content
            if "full_text" in law:
                law["content"] = law.pop("full_text")

            law_rank = law.get("rank")

            document_name = law.get("document_name", None)

            # print("keys: ", law.keys())

            formatted_laws.append(
                {
                    "citation_id": citation_id_counter,
                    "node_id": law.get("node_id"),
                    "title": law.get("title", None),
                    "citation": law.get("citation"),
                    "content": law.get("content"),
                    "document_id": law.get("document_id"),
                    "document_name": document_name,
                    "parent_id": law.get("parent_id", None),
                    "rank": law_rank,
                }
            )
            citation_id_counter += 1

            # flat các node con cháu, các node tham chiếu, sửa đổi ==> "direction": "INCOMING",
            # allowed_rel_types = {
            #     "CONTAINS", "REFERENCES", "IMPLEMENTS", "INTERPRETED_BY",
            #     "AMENDS", "REPEALS", "REPLACED_BY", "RELATED_TO"
            # }
            # Thống kế: số lượng node relationship, số con cháu "relation_type": "CONTAINS",
            relationships = law.get("relationships", [])

            logger.info(
                f"Length of relationships for law {law.get('node_id')}: {len(relationships)}"
            )

            descendants = []
            other_relationships = []
            for rel in relationships:
                related_node = rel.get("related_node", {})
                if RetrievalUtil.is_descendant_relationship(rel):
                    descendants.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": document_name,
                            "parent_id": related_node.get("node_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                        }
                    )
                    citation_id_counter += 1
                elif (
                    rel.get("relation_type") != "CONTAINS"
                    and rel.get("direction") == "OUTGOING"
                ):
                    other_relationships.append(
                        {
                            "citation_id": citation_id_counter,
                            "node_id": related_node.get("node_id"),
                            "document_id": related_node.get("document_id"),
                            "document_name": related_node.get(
                                "document_name", document_name
                            ),
                            "parent_id": related_node.get("node_id"),
                            "citation": related_node.get("citation"),
                            "content": related_node.get("text")
                            or related_node.get("full_text"),
                            "rank": law_rank,
                        }
                    )
                    citation_id_counter += 1

            formatted_laws.extend(descendants)
            formatted_laws.extend(other_relationships)

        logger.info(
            f"Flattened and formatted relevant laws, total count: {len(formatted_laws)}"
        )

        # Extended laws with descendants and other relationships
        logger.info(
            f"Total count after adding descendants and other relationships: {len(formatted_laws)}"
        )
        return formatted_laws

    @staticmethod
    def format_relevant_documents(relevant_documents: list[dict]) -> list[dict]:
        logger.info(
            f"Formatting relevant documents, total count: {len(relevant_documents)}"
        )

        return [
            {
                "document_id": doc.get("document_id"),
                "node_id": doc.get("node_id"),
                "document_name": doc.get("document_name"),
                "number": doc.get("number"),
                "title": doc.get("title"),
                "citation": doc.get("citation"),
                "effective_from": doc.get("effective_from"),
                "status": doc.get("status"),
            }
            for doc in relevant_documents
        ]
