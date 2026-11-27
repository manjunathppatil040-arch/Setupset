import json, os, sys
sys.path.insert(0,r'C:\Users\Manjunath\Desktop\hackers'); os.chdir(r'C:\Users\Manjunath\Desktop\hackers')
from src.models.registry import model_registry
models = model_registry.list_models()
for m in models:
    art = model_registry.load_model(m['name'])
    if not art: continue
    md=art.get('metadata',{})
    metrics=art.get('metrics',{})
    test_acc = ((metrics.get('test') or {}).get('accuracy'))
    base = ((metrics.get('test') or {}).get('baseline_accuracy'))
    above = (test_acc>base) if (test_acc is not None and base is not None) else None
    print(f"{m['name']}: test={test_acc} baseline={base} above={above} samples={md.get('train_samples')}")
