"""测试配置：使用独立测试数据库，每个测试重载所有模块。"""
import os
import sys
import pytest

os.environ["WORKBENCH_DB"] = "runtime/test_workbench.sqlite3"

TEST_DB = "runtime/test_workbench.sqlite3"


@pytest.fixture(autouse=True)
def clean_db():
    """重建测试数据库并清除缓存模块。"""
    try:
        os.remove(TEST_DB)
    except FileNotFoundError:
        pass
    # 清除 app 相关模块缓存
    for key in list(sys.modules.keys()):
        if key.startswith("app.") or key == "app":
            del sys.modules[key]
    yield
    try:
        os.remove(TEST_DB)
    except FileNotFoundError:
        pass