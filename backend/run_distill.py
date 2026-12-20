import sys
sys.path.insert(0, 'D:\\x141\\ZenolithProjects\\ZenolithAI\\backend')
from app.distillation import generate_synthetic_pairs, OllamaChatTeacher

teacher = OllamaChatTeacher(tag='zenolith-teacher:latest')
report = generate_synthetic_pairs(
    teacher=teacher,
    limit=100,
    dry_run=False,
    temperature=0.4,
)
print('Total:', report['total'])
print('Passed:', report['passed'])
print('Failed:', report['failed'])
print('Curated rows:', report.get('curated_rows', 0))
print('Curated path:', report.get('curated_path', 'N/A'))
print('Synthetic path:', report.get('synthetic_path', 'N/A'))
print('Report path:', report.get('report_path', 'N/A'))
