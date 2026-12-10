"""文件編號：依目前的文件格式設定檔（profile）的 doc_sequence 與 doc_numbers 推算。

序號 seq(日期) = base_seq + (日期 - base_date) 的天數；每個編號欄位以自己的 format 與 offset 產生。
設定檔沒有列出的編號欄位（例如只有一個文件編號的專案的 contractor_doc_no）為空字串。
需在 app context 中呼叫。
"""

from .profile import current


def report_seq(d):
    return current().seq(d)


def doc_no(d):
    return current().doc_no(d)


def contractor_doc_no(d):
    return current().contractor_doc_no(d)


def doc_values(d):
    """{"doc_no": …, "contractor_doc_no": …}"""
    return current().doc_values(d)
