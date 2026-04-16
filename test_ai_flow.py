# -*- coding: utf-8 -*-
"""
AI Model Test Script

Test:
1. DuckDuckGo search
2. Qwen image generation
3. Qwen text generation

Usage: python test_ai_flow.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.ai_models import (
    call_text_model,
    call_image_model,
    search_with_ddg
)


API_KEY = "sk-9aef9201082d495a9c850b34a93b5e28"
API_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

IMAGE_MODEL = {
    'api_url': API_URL,
    'api_key': API_KEY,
    'model_id': 'qwen-image-2.0',
    'provider': 'qwen'
}

TEXT_MODEL = {
    'api_url': API_URL,
    'api_key': API_KEY,
    'model_id': 'qwen3.5-flash',
    'provider': 'qwen'
}


def test_ddg_search():
    print("\n" + "="*60)
    print("Test 1: DuckDuckGo Search")
    print("="*60)

    query = "AI latest developments 2026"
    print(f"Query: {query}")

    try:
        results = search_with_ddg(query, max_results=5)
        print(f"\nFound {len(results)} results:")
        for i, r in enumerate(results, 1):
            print(f"\n[{i}] {r['title'][:60]}")
            print(f"    {r['snippet'][:80]}...")
        print("\n[PASS] DuckDuckGo search OK!")
        return results
    except Exception as e:
        print(f"\n[FAIL] DuckDuckGo search failed: {e}")
        return []


def test_image_generation():
    print("\n" + "="*60)
    print("Test 2: Qwen Image Generation")
    print("="*60)

    prompt = "Create a beautiful mountain landscape at sunset, professional photography style"

    print(f"Prompt: {prompt}")
    print("Generating image...")

    try:
        image = call_image_model(prompt, IMAGE_MODEL)

        if image:
            output_path = "test_output_image.png"
            image.save(output_path)
            print(f"\n[PASS] Image generated! Saved to: {output_path}")
            print(f"   Size: {image.size}")
            return True
        else:
            print("\n[FAIL] Image generation returned empty")
            return False
    except Exception as e:
        print(f"\n[FAIL] Image generation failed: {e}")
        return False


def test_text_generation():
    print("\n" + "="*60)
    print("Test 3: Qwen Text Generation")
    print("="*60)

    prompt = "What is artificial intelligence? Answer in 50 words or less."

    print(f"Prompt: {prompt[:50]}...")
    print("Generating text...")

    try:
        result = call_text_model(prompt, TEXT_MODEL)
        print(f"\nResult: {result[:200]}...")
        print(f"[PASS] Text generation OK! (length: {len(result)} chars)")
        return result
    except Exception as e:
        print(f"\n[FAIL] Text generation failed: {e}")
        return None


def test_article_generation():
    print("\n" + "="*60)
    print("Test 4: Article Generation Flow")
    print("="*60)

    topic = "AI in education"

    # Step 1: Search
    print(f"\n[Step 1] Search: {topic}")
    search_results = search_with_ddg(topic, max_results=3)
    if search_results:
        print(f"   Got {len(search_results)} results")

    # Step 2: Generate article
    search_context = "\n".join([
        f"- {r['title']}: {r['snippet'][:50]}"
        for r in search_results[:3]
    ]) if search_results else ""

    prompt = f"""Based on the following information, write a short article intro (100 words):

Search results:
{search_context}

Topic: {topic}

Requirements:
- Professional but easy to understand
- Natural paragraphs, no lists
- Plain text only, no markdown
"""

    print(f"\n[Step 2] Generate article content")
    try:
        result = call_text_model(prompt, TEXT_MODEL)
        print(f"\nResult: {result[:200]}...")
        print(f"\n[PASS] Article generation OK!")
        return result
    except Exception as e:
        print(f"\n[FAIL] Article generation failed: {e}")
        return None


def main():
    print("="*60)
    print("AI Model Test Script")
    print("="*60)

    os.makedirs("test_output", exist_ok=True)
    os.chdir("test_output")

    results = {
        "search": False,
        "image": False,
        "text": False,
        "article": False
    }

    results["search"] = bool(test_ddg_search())
    results["image"] = test_image_generation()
    results["text"] = bool(test_text_generation())
    results["article"] = bool(test_article_generation())

    print("\n" + "="*60)
    print("Test Results Summary")
    print("="*60)
    for test, passed in results.items():
        status = "[PASS]" if passed else "[FAIL]"
        print(f"  {test}: {status}")

    passed_count = sum(results.values())
    print(f"\nTotal: {passed_count}/{len(results)} tests passed")

    if passed_count == len(results):
        print("\n*** ALL TESTS PASSED! ***")
    else:
        print("\n[WARNING] Some tests failed")


if __name__ == "__main__":
    main()
