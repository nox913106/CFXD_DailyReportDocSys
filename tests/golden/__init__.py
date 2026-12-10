"""PDF 黃金測試（golden tests）：合成範本、固定情境資料、產生器（harness）與正規化。

這些模組以檔案路徑載入（harness 用 python -I 執行，不把測試目錄加進 sys.path），
彼此之間也一律用檔案路徑載入，不依賴套件匯入。
"""
