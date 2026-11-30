export function bestVideoModel(models, { ratio, duration, imageCount, resolution = '480p' }, allowFallback = false) {
  const candidates = models.flatMap(model => {
    if (!model.ratios.includes(ratio) || !model.durations.includes(duration) ||
        (imageCount > 1 && !model.supports_multiple_images)) return []
    return Object.entries(model.rates).flatMap(([size, rate]) => {
      const estimate = Number(rate) * duration + Number(model.image_input_rate_usd || 0) * imageCount
      if (!Number.isFinite(estimate) || estimate <= 0 || (size !== resolution && !allowFallback)) return []
      return [{ model, resolution: size, estimate }]
    })
  })
  return candidates.sort((a, b) =>
    Number(b.resolution === resolution) - Number(a.resolution === resolution) ||
    a.estimate - b.estimate || a.model.id.localeCompare(b.model.id))[0] || null
}
