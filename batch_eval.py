import os
import medmnist
from medmnist import INFO
import numpy as np
from sklearn.metrics import accuracy_score

def evaluate(dataset_name="pneumoniamnist", split="test"):
    # Load dataset info
    info = INFO[dataset_name]
    DataClass = getattr(medmnist, info["python_class"])

    # Load the split (test by default)
    data = DataClass(split=split, download=True)
    x, y = data.imgs, data.labels

    print(f"Dataset: {dataset_name}")
    print(f"Split: {split}")
    print(f"Samples: {len(x)}")

    # Example evaluation: random predictions
    # (Later you will replace this with your model’s predictions)
    y_true = y.flatten()
    n_classes = len(info["label"])  # number of classes comes from label dict
    y_pred = np.random.randint(0, n_classes, size=len(y_true))


    acc = accuracy_score(y_true, y_pred)
    print(f"Random baseline accuracy: {acc:.4f}")

if __name__ == "__main__":
    # Default: PneumoniaMNIST test split
    evaluate("pneumoniamnist", "test")
