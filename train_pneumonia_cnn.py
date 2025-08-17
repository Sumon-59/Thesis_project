# train_pneumonia_cnn.py
# Tiny CNN on MedMNIST (PneumoniaMNIST). CPU-friendly, ~1–3 minutes.

import torch
from torch import nn, optim
from torch.utils.data import DataLoader
from torchvision import transforms
import medmnist
from medmnist import INFO

DATASET = "pneumoniamnist"
info = INFO[DATASET]
DataClass = getattr(medmnist, info["python_class"])
n_classes = len(info["label"])

# transforms
tfm = transforms.Compose([
    transforms.ToTensor(),                    # [0,1], shape (C,H,W)
])

# datasets
train_set = DataClass(split="train", download=True, transform=tfm)
val_set   = DataClass(split="val",   download=True, transform=tfm)
test_set  = DataClass(split="test",  download=True, transform=tfm)

# loaders
train_loader = DataLoader(train_set, batch_size=128, shuffle=True, num_workers=0)
val_loader   = DataLoader(val_set,   batch_size=256, shuffle=False, num_workers=0)
test_loader  = DataLoader(test_set,  batch_size=256, shuffle=False, num_workers=0)

# model: 1-channel input, 28x28
class TinyCNN(nn.Module):
    def __init__(self, num_classes):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(1, 16, 3, padding=1), nn.ReLU(),
            nn.MaxPool2d(2),                 # 14x14
            nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(),
            nn.MaxPool2d(2),                 # 7x7
            nn.Flatten(),
            nn.Linear(32*7*7, 64), nn.ReLU(),
            nn.Linear(64, num_classes),
        )
    def forward(self, x):
        return self.net(x)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model = TinyCNN(n_classes).to(device)
criterion = nn.CrossEntropyLoss()
optimizer = optim.Adam(model.parameters(), lr=1e-3)

def accuracy(loader):
    model.eval()
    correct = total = 0
    with torch.no_grad():
        for imgs, targets in loader:
            imgs = imgs.to(device)
            # targets from MedMNIST are shape (B,1); squeeze to (B,)
            targets = targets.squeeze().long().to(device)
            logits = model(imgs)
            preds = logits.argmax(dim=1)
            correct += (preds == targets).sum().item()
            total += targets.numel()
    return correct / total if total else 0.0

EPOCHS = 3  # keep short; raise later if you want higher accuracy
for epoch in range(1, EPOCHS+1):
    model.train()
    running_loss = 0.0
    for imgs, targets in train_loader:
        imgs = imgs.to(device)
        targets = targets.squeeze().long().to(device)

        optimizer.zero_grad()
        logits = model(imgs)
        loss = criterion(logits, targets)
        loss.backward()
        optimizer.step()

        running_loss += loss.item() * targets.size(0)

    train_acc = accuracy(train_loader)
    val_acc = accuracy(val_loader)
    print(f"Epoch {epoch}/{EPOCHS} | loss={running_loss/len(train_set):.4f} | "
          f"train_acc={train_acc:.3f} | val_acc={val_acc:.3f}")

# final test accuracy
test_acc = accuracy(test_loader)
print(f"TEST accuracy: {test_acc:.4f}")

# Save trained model
import os
os.makedirs("models", exist_ok=True)
torch.save(model.state_dict(), "models/pneumonia_cnn.pth")
print("Model saved at models/pneumonia_cnn.pth")

