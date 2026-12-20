import sys
sys.path.insert(0, 'D:\\x141\\ZenolithProjects\\ZenolithAI\\backend')
from app.distillation import generate_synthetic_pairs, OllamaChatTeacher

teacher = OllamaChatTeacher(tag='zenolith-teacher:latest')
report = generate_synthetic_pairs(
    teacher=teacher,
    limit=20,
    dry_run=True,
    temperature=0.4,
)
print('Total:', report['total'])
print('Passed:', report['passed'])
print('Failed:', report['failed'])
for item in report['items'][:5]:
    passed = item['filter_passed']
    category = item['category']
    prompt = item['prompt'][:60]
    reasons = item['filter_reasons']
    print(f'  [{passed}] {category}: {prompt}...')
    if reasons:
        print(f'    reasons: {reasons}')
