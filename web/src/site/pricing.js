// Published commission per category: price to you = provider cost x (1 + commission). Tax is added at checkout.
export const CATEGORIES = [
  { id: 'chat', name: 'Chat and context models', examples: 'Fast models for conversation, summaries and keeping context', commission: 20 },
  { id: 'multimodal', name: 'Multimodal models', examples: 'Frontier models that read images and files and write code', commission: 10 },
  { id: 'image', name: 'Image generation', examples: 'Image models in Images and in chat', commission: 30 },
  { id: 'video', name: 'Video generation', examples: 'Video models in Video Studio', commission: 50 },
  { id: 'compute', name: 'Servers and rendering', examples: 'Sandboxes that build and run your apps, video rendering', commission: 40 },
]

export const MINIMUM_TOP_UP = 10
export const REFUND_DAYS = 60

export function customerPrice(providerCost, commission) {
  return providerCost * (1 + commission / 100)
}

// The refund example used on the pricing page and in the Refund Policy.
export function refundFor({ paid, tax, used }) {
  const net = paid - tax
  const unused = Math.max(0, net - used)
  return { unused, taxBack: unused * tax / net, total: unused * paid / net }
}
