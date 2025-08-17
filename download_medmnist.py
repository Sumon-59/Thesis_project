# download_medmnist.py
from medmnist import PneumoniaMNIST
from pathlib import Path

# 1) ডেটাসেট ডাউনলোড (train split)
dataset = PneumoniaMNIST(split="train", download=True)
print("Train samples:", len(dataset))

# 2) আউটপুট ফোল্ডার
out_dir = Path("data/images/pneumonia_mnist")
out_dir.mkdir(parents=True, exist_ok=True)

# 3) প্রথম 5টা স্যাম্পল ইমেজ সেভ (dataset[i][0] == PIL.Image)
for i in range(5):
    img, label = dataset[i]  # img: PIL.Image.Image, label: int or array-like
    img.save(out_dir / f"pneumonia_{i}_label_{int(label)}.png")

print("Saved 5 images to:", out_dir.resolve())
