// Shared copy for model privacy badges and explanations.
export const PRIVACY_LEVELS = {
  ok: { label: 'No training · zero retention', short: 'Private', tone: 'ok' },
  retention: { label: 'No training · may retain data', short: 'May retain', tone: 'warn' },
  training: { label: 'Provider may train on your data', short: 'Trains on data', tone: 'danger' },
  unknown: { label: 'Provider details not synced yet', short: 'Unverified', tone: 'muted' },
}

export const PRIVACY_POLICIES = [
  { id: 'zdr', label: 'Zero retention only', hint: 'Strictest. Only providers that keep nothing after answering. Fewer models, sometimes pricier.' },
  { id: 'no_training', label: 'No training', badge: 'Recommended', hint: 'Providers may keep requests briefly (e.g. abuse checks) but never train on them.' },
  { id: 'any', label: 'Any provider', hint: 'Widest choice and lowest prices. Some providers may train on what you send.' },
]

export const PRIVACY_WHY = [
  'Your prompts, files and code are sent to the company that runs the model.',
  'If a provider trains on your data, pieces of your code, keys or customer data can end up in future models and be reproduced for other people.',
  'If a provider retains data, even without training, a copy sits on someone else\'s servers for a while. It can leak, be handed over under a legal request or be read by staff.',
  'Never send secrets (API keys, passwords, personal data) to any model. Kaelia blocks known secret files but cannot recognise every key pasted into code.',
  'The provider\'s home country decides which laws apply to your data.',
]

export const privacyLevel = privacy => PRIVACY_LEVELS[privacy?.level] || PRIVACY_LEVELS.unknown
