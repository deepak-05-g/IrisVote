export async function createSyntheticIris(): Promise<File> {
  const size = 320;
  const center = size / 2;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("The browser could not generate an iris fixture.");

  const pixels = context.createImageData(size, size);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const dx = x - center;
      const dy = y - center;
      const radius = Math.hypot(dx, dy);
      const angle = Math.atan2(dy, dx);
      let value = 220;
      if (radius < 34) {
        value = 12;
      } else if (radius <= 96) {
        value = Math.floor(105 + 24 * Math.sin(angle * 19) + 18 * Math.sin(radius * 0.55 + angle * 7));
      }
      const offset = 4 * (y * size + x);
      pixels.data.set([value, value, value, 255], offset);
    }
  }
  context.putImageData(pixels, 0, 0);
  const image = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!image) throw new Error("The browser could not generate an iris fixture.");
  return new File([image], "generated-iris.png", { type: "image/png" });
}
