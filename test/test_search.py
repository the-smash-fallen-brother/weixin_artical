"""
测试联网搜索功能
"""
import os
import sys

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 切换到项目根目录
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_search(topic, num_results=8):
    """测试搜索功能"""
    print(f"\n{'='*60}")
    print(f"测试搜索: {topic}")
    print(f"{'='*60}\n")

    from app.services.article import search_facts

    results = search_facts(topic, num_results=num_results)

    if results:
        print(f"\n✅ 搜索成功！返回结果长度: {len(results)} 字符")
        print(f"\n{'='*60}")
        print("搜索结果内容:")
        print(f"{'='*60}")
        print(results)
        print(f"{'='*60}")
    else:
        print("\n❌ 搜索失败或无结果")

    return results


if __name__ == "__main__":
    # 测试多个关键词
    topics = [
        "openclaw 使用教程",
        "AI 数字员工",
        "openclaw 炒股案例",
    ]

    for topic in topics:
        test_search(topic)
        print("\n")
