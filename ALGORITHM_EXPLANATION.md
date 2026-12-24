# Iris processing and comparison

The implementation is `opencv-hough-rubber-sheet-gabor-v1` with packed template format 1. Processing behavior, bit order and the comparator remain compatible with the earlier project.

| Stage | Computation |
| --- | --- |
| 1. Original | Generate an angular and radial texture for A or B. B includes a controlled bright spot. The failed example uses flat pixels. |
| 2. Grayscale | Validate PNG/JPEG structure and dimensions before a single grayscale decode. Measure contrast and Laplacian variance. A standard deviation below 12 fails. |
| 3. Pupil | Threshold the 12th percentile clamped to 10–55. Apply a 3×3 opening and select a central circular dark contour using area, radius and circularity checks. |
| 4. Outer boundary | Blur with a 9×9 Gaussian kernel and run gradient Hough circles. Favor a plausible circle with small normalized pupil offset. |
| 5. Segmentation | The two estimated circles delimit the annulus. The visualization isolates that region. |
| 6. Normalization | At 256 angles, interpolate 64 radial samples from pupil to iris boundary using bilinear remapping. This produces a 64×256 strip with angle along the horizontal axis. |
| 7. Gabor features | Filter the strip with two 31×1 kernels at phase offsets 0 and π/2, wavelength 8 and sigma 4. The signs encode two phase planes. The teaching image shows response magnitude. |
| 8. Mask | Accept normalized intensities 10–245 and erode valid support with a 31-column kernel. Require at least 45% support. The teaching image displays 64×16 block coverage. The actual validity mask remains private. |
| 9. Matching | Compare processed same-eye templates from other registrations and return real status and counts. A teaching preview alone creates no match. |

![Sample B highlighting a deliberately excluded glare region](docs/screenshots/sample-b.png)

## Distance and alert rules

Both the code and the replicated validity mask contain 32,768 bits, each packed into 4,096 bytes in most-significant-bit-first order. The service encrypts them separately with Fernet. Unsupported algorithm or format metadata prevents comparison.

For each integer angular shift from −8 through +8, roll the candidate code and mask along the angular axis. Intersect the shifted candidate mask with the query mask. Skip shifts with fewer than 2,048 common bits. Divide the number of differing valid bits by the number of common bits. Keep the smallest distance, preferring smaller absolute shifts on ties. No acceptable overlap yields a comparison failure.

The default inclusive threshold is 0.30. The service compares at most 100 eligible candidate templates and retains the best score per other registration for alerting. Exceeding the limit yields an explicit incomplete outcome. An exact repeat can produce zero distance. Distance measures disagreement among usable bits. It cannot establish a person's identity, intent or eligibility.

Circular localization, intensity masking and a provisional threshold have important limits under off-axis views, glare, eyelid occlusion and different sensors. No liveness detection is included. See the [evaluation protocol](research/iris_evaluation/README.md).
