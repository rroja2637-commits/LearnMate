import sys
sys.path.insert(0, r'c:\LearnMate\backend')
from ai import generate_json, AIServiceError, AIConfigurationError, AIRateLimitError
from config import OPENAI_API_KEY, OPENAI_MODEL

print(f'Key present: {bool(OPENAI_API_KEY)}')
print(f'Model: {OPENAI_MODEL}')

try:
    result = generate_json(
        "You are a helpful assistant. Return JSON with 'answer' key.",
        {"question": "What is 2+2?"}
    )
    print(f'Result: {result}')
except AIServiceError as e:
    print(f'AI Service Error: {e}')
    if hasattr(e, 'status_code'):
        print(f'Status code: {e.status_code}')
except Exception as e:
    print(f'Other error: {type(e).__name__}: {e}')