// Public legal documents. Drafts until reviewed by a lawyer; every page says so.
// Versions must match LEGAL_VERSIONS in src/synvio/cloud/public_site.py for the documents accepted at sign-up.

// Details the owner still has to confirm; shown as visible placeholders, never invented.
export const COMPANY = {
  name: 'SYNVIO Core',
  legalName: '[legal entity name — to be confirmed]',
  address: '[registered address — to be confirmed]',
  registration: '[registration and VAT number — to be confirmed]',
  country: '[country of establishment — to be confirmed]',
  support: 'support@usekaelia.xyz',
  privacy: 'privacy@usekaelia.xyz',
  security: 'security@usekaelia.xyz',
}

export const DRAFT_NOTE = 'Draft for review. Kaelia is in private beta and payments are not open. This document will be finalised before public sign-up and before any payment is taken.'

// Services that receive data to run Kaelia, from the code and deployment configuration.
export const SUBPROCESSORS = [
  { name: 'Vercel Inc.', purpose: 'Hosting, serverless functions, AI Gateway (routing requests to model providers), sandboxed code execution', data: 'Account identifiers, prompts, files and outputs while a request runs, technical logs', location: 'USA / EU regions' },
  { name: 'Upstash Inc.', purpose: 'Database (Redis) for conversations, projects, tasks and usage records', data: 'Workspace content and usage records', location: 'Configured region' },
  { name: 'Supabase Inc.', purpose: 'Sign-in and accounts', data: 'Email address, password hash, sign-in timestamps', location: 'Configured region' },
  { name: 'Model providers via Vercel AI Gateway or OpenRouter (e.g. OpenAI, Anthropic, Google, xAI)', purpose: 'Generating replies, code, images, motion and video with the model you choose', data: 'Prompts, attached files and images for that request', location: 'USA and other provider regions' },
  { name: 'GitHub Inc.', purpose: 'Importing and publishing repositories you connect', data: 'Repository contents and the access you grant', location: 'USA' },
  { name: 'Paddle.com Market Ltd (planned)', purpose: 'Payments as Merchant of Record: checkout, tax, invoices, refunds', data: 'Billing details you give Paddle; Kaelia does not receive card numbers', location: 'UK / EU' },
]

export const COOKIES = [
  { name: '__Host-synvio', kind: 'Cookie, strictly necessary', purpose: 'Keeps you signed in. HttpOnly, Secure, SameSite=Strict; not readable by scripts.', lifetime: 'Up to 1 hour, renewed while you work' },
  { name: 'synvio-theme-v1', kind: 'Local storage, preference', purpose: 'Remembers light or dark mode on this device.', lifetime: 'Until you clear it' },
  { name: 'synvio-spend-cap-v3', kind: 'Local storage, preference', purpose: 'Remembers the spending cap you set in the composer.', lifetime: 'Until you clear it' },
]

const section = (title, ...body) => ({ title, body })

export const DOCUMENTS = {
  terms: {
    title: 'Terms of Service', version: '0.1', updated: '1 December 2026',
    summary: 'The rules for using Kaelia: what we provide, what you may not do, who owns what you make, and how payments and refunds work.',
    sections: [
      section('1. Who we are', `Kaelia is an AI workspace operated by ${COMPANY.legalName} ("we"), ${COMPANY.address}, ${COMPANY.registration}. Contact: ${COMPANY.support}.`),
      section('2. The service', 'Kaelia lets you chat with AI models, build and preview applications, generate images, motion and video, browse the web with an assistant and work with your repositories. Features in beta may change or stop. Outputs are produced by third-party AI models and can be wrong; check them before you rely on them.'),
      section('3. Your account', 'You must be at least 18 years old, or the age of majority where you live. Keep your sign-in details private; you are responsible for activity in your account. During the private beta, access is by invitation.'),
      section('4. Acceptable use', 'Follow the Acceptable Use Policy. We may suspend features or accounts that break it, put others at risk or break the law, and will tell you why unless the law prevents us.'),
      section('5. Your content and outputs', 'You keep your rights in what you upload and in the outputs you create, as far as the law and the model provider terms allow. You give us the permission needed to store, process and display your content only to run the service for you. We do not use your content to train models.'),
      section('6. Prices, payments and taxes', 'Prices are listed on the Pricing page: the model or server cost from the provider plus a published commission. Payments are processed by Paddle as Merchant of Record, which also charges the applicable sales tax or VAT and issues your invoice. There are no subscriptions, no inactivity fees and no hidden charges.'),
      section('7. Refunds', 'Unused balance can be refunded in proportion to what you have not used, to the original payment method, as described in the Refund Policy. Balance cannot be withdrawn as cash or transferred to another person.'),
      section('8. Availability and changes', 'We aim to keep Kaelia available but do not guarantee uninterrupted service. We will announce material changes to these terms at least 30 days in advance; if you do not agree, you can close your account and get a refund of unused balance.'),
      section('9. Liability', 'Nothing in these terms limits liability that cannot be limited by law, including your rights as a consumer. Otherwise, our total liability is limited to the amount you paid us in the 12 months before the claim.'),
      section('10. Ending the agreement', 'You can delete your account at any time in Settings. We may end the agreement with 30 days notice, or immediately for serious breaches. Unused balance is refunded under the Refund Policy, unless the account was closed for fraud.'),
      section('11. Law and disputes', `These terms are governed by the law of ${COMPANY.country}. If you are a consumer, you also keep the protection of the mandatory law of your country of residence. Contact ${COMPANY.support} first; we reply within 2 business days.`),
    ],
  },
  privacy: {
    title: 'Privacy Policy', version: '0.1', updated: '1 December 2026',
    summary: 'What personal data Kaelia collects, why, who receives it, how long we keep it and how to exercise your rights.',
    sections: [
      section('1. Controller', `${COMPANY.legalName}, ${COMPANY.address}. Privacy contact: ${COMPANY.privacy}.`),
      section('2. What we collect', 'Account data: email address and, if you give one, a display name. Workspace content: conversations, projects, files, images, motion and video you create, and repositories you connect. Usage and billing records: what each request cost. Technical logs: request time, errors and a hashed network address, without prompt contents. Waitlist: your email and the consents you gave, with the document versions. We do not collect card numbers (Paddle does), dates of birth, phone numbers or tracking analytics.'),
      section('3. Why and on what basis', 'To provide the service you asked for (contract). To keep billing and tax records (legal obligation). To secure the service and prevent abuse (legitimate interest). To send product updates only if you opted in (consent, which you can withdraw at any time).'),
      section('4. Who receives it', 'Only the subprocessors listed on the Subprocessors page, to run the service. The model you choose receives the prompt and attachments of that request. We do not sell personal data or share it for advertising.'),
      section('5. International transfers', 'Some subprocessors are in the USA. Transfers rely on the EU–US Data Privacy Framework where the recipient is certified, or on Standard Contractual Clauses.'),
      section('6. How long we keep it', 'Workspace content until you delete it or your account. Waitlist entries for up to 2 years. Technical logs for 30 days. Billing records for the period required by tax law, separated from your content. Deleted accounts are erased from active systems within 30 days.'),
      section('7. Your rights', `You can access, export, correct or delete your data, object to processing, restrict it and withdraw consent. Export and deletion are in Settings; for anything else write to ${COMPANY.privacy}. We reply within one month. You can also complain to a data protection authority, in Poland the President of the Personal Data Protection Office (UODO).`),
      section('8. Security', 'Sessions use HttpOnly, Secure, SameSite=Strict cookies. Data is encrypted in transit. Code runs in isolated sandboxes. Report vulnerabilities to ' + COMPANY.security + '.'),
      section('9. Children', 'Kaelia is not for people under 18 and we do not knowingly collect their data.'),
      section('10. Changes', 'We announce material changes in the app and by email before they apply.'),
    ],
  },
  refunds: {
    title: 'Refund Policy', version: '0.1', updated: '1 December 2026',
    summary: 'Unused balance comes back to you in proportion to what you have not used. Here is exactly how it is calculated.',
    sections: [
      section('Payments are not open yet', 'This policy describes how refunds will work when payments open. Nothing can be charged during the private beta.'),
      section('How balance works', 'You add balance in advance (minimum shown at checkout). Each request uses balance at the price shown before you send it. Balance does not expire and there are no monthly fees.'),
      section('Proportional refunds', 'You can ask for a refund of the unused part of any top-up within 60 days of paying it. The refund goes back to the original payment method through Paddle, together with the matching share of the tax you paid. Top-ups are used oldest first.'),
      section('Example', 'You pay $12.30: $10.00 of balance plus $2.30 VAT. You use $4.00. Unused: $6.00. Refund: $6.00 plus the matching VAT, $1.38, so $7.38 in total.'),
      section('What is not refundable', 'Balance already used, promotional or bonus balance, and balance from accounts closed for fraud or abuse. After 60 days, unused balance stays in your account to use; it does not expire.'),
      section('Cash withdrawals', 'Balance is not money held for you and cannot be paid out as cash, to a bank account or to another person. Refunds only go back to the payment method that was charged.'),
      section('Your statutory rights', 'Before your first top-up you agree that the service starts immediately. Where the law gives you a right of withdrawal, the proportional refund above always returns at least what the law requires for the unused part.'),
      section('How to ask', `In Settings > Billing choose the top-up and press Refund unused balance, or write to ${COMPANY.support}. Refunds are confirmed by Paddle, usually within 5–10 business days.`),
    ],
  },
  cookies: {
    title: 'Cookie Policy', version: '0.1', updated: '1 December 2026',
    summary: 'Kaelia uses one strictly necessary cookie and two local preferences. No advertising or tracking cookies, so there is no consent banner.',
    sections: [
      section('What we use', 'The table below lists everything Kaelia stores in your browser. None of it is used for advertising, analytics profiles or tracking across sites.'),
      section('Why there is no banner', 'Strictly necessary storage and preferences you set yourself do not need consent. If we ever add optional analytics, we will ask first, and refusing will be as easy as accepting.'),
      section('Third parties', 'The payment page (Paddle) will set its own cookies only on that page, under its own policy.'),
    ],
  },
  'acceptable-use': {
    title: 'Acceptable Use Policy', version: '0.1', updated: '1 December 2026',
    summary: 'What you may not use Kaelia for.',
    sections: [
      section('Do not use Kaelia to', 'Create sexual content involving minors, or any content that sexualises real people without consent. Make deceptive impersonations (deepfakes) of real people or organisations. Write or run malware, attack systems or get around security controls. Send spam or run scams. Harass, threaten or incite violence. Infringe others\' intellectual property or privacy. Break the usage policies of the model providers.'),
      section('Agents and the browser', 'You are responsible for what you ask Kaelia\'s agents to do on websites and in your accounts. Kaelia will not enter passwords or payment details for you, solve CAPTCHAs, or take irreversible actions without your confirmation.'),
      section('Enforcement', 'We may refuse requests, pause tasks or suspend accounts that break this policy, and report illegal content where the law requires.'),
    ],
  },
  subprocessors: {
    title: 'Subprocessors', version: '0.1', updated: '1 December 2026',
    summary: 'The services that process data so Kaelia can run, what they receive and where.',
    sections: [section('Changes', 'We update this list before adding a new subprocessor that receives personal data.')],
  },
}

export const DOCUMENT_ORDER = ['terms', 'privacy', 'refunds', 'cookies', 'acceptable-use', 'subprocessors']
