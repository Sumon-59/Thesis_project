# predict_pneumonia.py  (MATCHES training architecture)
import os
import sys
from pathlib import Path
import torch
import torch.nn as nn
from PIL import Image
from torchvision import transforms

# ---------- MODEL: same as in training (self.net = nn.Sequential) ----------
class SimpleCNN(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(1, 16, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2),  # 1x28x28 -> 16x14x14
            nn.Conv2d(16, 32, kernel_size=3, padding=1), nn.ReLU(), nn.MaxPool2d(2), # -> 32x7x7
            nn.Flatten(),
            nn.Linear(32*7*7, 64), nn.ReLU(),
            nn.Linear(64, 2)  # 2 classes: Normal(0), Pneumonia(1)
        )

    def forward(self, x):
        return self.net(x)

# ---------- transforms ----------
to_tensor = transforms.Compose([
    transforms.Grayscale(num_output_channels=1),
    transforms.Resize((28, 28)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.5], std=[0.5]),
])

# ---------- weight loader ----------
def load_weights(model, candidates):
    for p in candidates:
        if Path(p).exists():
            state = torch.load(p, map_location="cpu")
            model.load_state_dict(state, strict=True)  # keys like 'net.0.weight', etc.
            print(f"[OK] loaded weights: {p}")
            return True
    print(f"[ERR] Model weights not found. Expected at one of: {candidates}")
    return False

def predict_image(img_path: str):
    model = SimpleCNN()
    ckpt_candidates = ["models/pneumonia_cnn.pth", "pneumonia_cnn.pth"]
    if not load_weights(model, ckpt_candidates):
        sys.exit(1)
    model.eval()

    img = Image.open(img_path).convert("L")
    x = to_tensor(img).unsqueeze(0)  # [1,1,28,28]

    with torch.no_grad():
        logits = model(x)
        prob = torch.softmax(logits, dim=1)[0].cpu().numpy()
        pred = int(prob.argmax())

    label_map = {0: "Normal", 1: "Pneumonia"}
    print(f"Image: {img_path}")
    print(f"Prediction: {label_map[pred]}  (probs={prob.tolist()})")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python predict_pneumonia.py <path_to_image>")
        sys.exit(1)
    predict_image(sys.argv[1])
