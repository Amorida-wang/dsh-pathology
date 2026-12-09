/* Canvas viewer: image + optional mask overlay, wheel zoom, drag pan. */
class ImageViewer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.image = null;
    this.mask = null;
    this.showMask = false;
    this.scale = 1;
    this.offsetX = 0;
    this.offsetY = 0;
    this.dragging = false;
    this.last = { x: 0, y: 0 };

    canvas.addEventListener("wheel", (event) => this.onWheel(event), { passive: false });
    canvas.addEventListener("pointerdown", (event) => this.onDown(event));
    canvas.addEventListener("pointermove", (event) => this.onMove(event));
    canvas.addEventListener("pointerup", () => this.onUp());
    window.addEventListener("resize", () => this.draw());
    this.draw();
  }

  setImage(image) {
    this.image = image;
    this.fit();
  }

  setMask(mask) {
    this.mask = mask;
    this.draw();
  }

  fit() {
    const { width, height } = this.canvas;
    if (!this.image) return;
    this.scale = Math.min(width / this.image.width, height / this.image.height) * 0.95;
    this.offsetX = (width - this.image.width * this.scale) / 2;
    this.offsetY = (height - this.image.height * this.scale) / 2;
    this.draw();
  }

  zoom(factor) {
    const { width, height } = this.canvas;
    const cx = width / 2;
    const cy = height / 2;
    const ratio = 1 - factor;
    this.offsetX += (cx - this.offsetX) * ratio;
    this.offsetY += (cy - this.offsetY) * ratio;
    this.scale *= factor;
    this.draw();
  }

  onWheel(event) {
    event.preventDefault();
    this.zoom(event.deltaY < 0 ? 1.1 : 0.9);
  }

  onDown(event) {
    this.dragging = true;
    this.last = { x: event.clientX, y: event.clientY };
    this.canvas.classList.add("dragging");
  }

  onMove(event) {
    if (!this.dragging) return;
    this.offsetX += event.clientX - this.last.x;
    this.offsetY += event.clientY - this.last.y;
    this.last = { x: event.clientX, y: event.clientY };
    this.draw();
  }

  onUp() {
    this.dragging = false;
    this.canvas.classList.remove("dragging");
  }

  draw() {
    const { ctx, canvas } = this;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!this.image) {
      ctx.fillStyle = "#8b93a7";
      ctx.fillText("选择样本后加载图像", 16, 24);
      return;
    }
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(this.image, this.offsetX, this.offsetY,
                  this.image.width * this.scale, this.image.height * this.scale);
    if (this.showMask && this.mask) {
      ctx.globalAlpha = 0.45;
      ctx.drawImage(this.mask, this.offsetX, this.offsetY,
                    this.mask.width * this.scale, this.mask.height * this.scale);
      ctx.globalAlpha = 1;
    }
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    this.canvas.width = rect.width;
    this.canvas.height = rect.height;
    this.draw();
  }
}