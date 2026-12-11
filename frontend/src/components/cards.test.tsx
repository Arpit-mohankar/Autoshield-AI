import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { formatINR, validateImage } from '../lib/format'
import { swiftClaim, swiftQuote } from '../test/fixtures'
import { ClaimCard } from './ClaimCard'
import { MessageBubble } from './MessageBubble'
import { QuoteTable } from './QuoteTable'

describe('formatINR', () => {
  it('uses Indian digit grouping', () => {
    expect(formatINR(520000)).toBe('₹5,20,000')
    expect(formatINR(18757)).toBe('₹18,757')
  })
})

describe('validateImage', () => {
  it('accepts small JPEGs and rejects other types or large files', () => {
    expect(validateImage(new File(['x'], 'a.jpg', { type: 'image/jpeg' }))).toBeNull()
    expect(validateImage(new File(['x'], 'a.gif', { type: 'image/gif' }))).toMatch(
      /JPEG, PNG or WebP/,
    )
    const big = new File([new Uint8Array(6 * 1024 * 1024)], 'big.png', { type: 'image/png' })
    expect(validateImage(big)).toMatch(/5 MB/)
  })
})

describe('QuoteTable', () => {
  it('shows each plan total from the structured quote', () => {
    render(<QuoteTable quote={swiftQuote} />)
    expect(screen.getByText(/IDV/)).toHaveTextContent('₹5,20,000')
    for (const total of ['₹4,030', '₹18,757', '₹20,966']) {
      expect(screen.getByText(total)).toBeInTheDocument()
    }
    expect(screen.getAllByText(/NCB −₹3,120/)).toHaveLength(2)
  })

  it('marks unavailable plans', () => {
    const quote = {
      ...swiftQuote,
      plans: [
        { ...swiftQuote.plans[2], available: false, note: 'Only for cars up to 5 years old' },
      ],
    }
    render(<QuoteTable quote={quote} />)
    expect(screen.getByText('N/A')).toBeInTheDocument()
    expect(screen.getByText(/up to 5 years/)).toBeInTheDocument()
  })
})

describe('ClaimCard', () => {
  it('shows claim id, damaged parts, payout and the surveyor note', () => {
    render(<ClaimCard claim={swiftClaim} />)
    expect(screen.getByText('CLM-2026-000003')).toBeInTheDocument()
    expect(screen.getByText('Surveyor visit needed')).toBeInTheDocument()
    expect(screen.getByText('Hood')).toBeInTheDocument()
    const payoutRow = screen.getByText('Estimated payout').parentElement!
    expect(within(payoutRow).getByText('₹45,500')).toBeInTheDocument()
    expect(screen.getByText(/licensed surveyor will contact you/)).toBeInTheDocument()
  })
})

describe('MessageBubble', () => {
  it('hides the LLM markdown table when a structured card is shown', () => {
    const content = 'Your plans:\n\n| Plan | Total |\n|---|---|\n| Comprehensive | Rs 99,999 |'
    render(
      <MessageBubble
        message={{
          id: '1',
          role: 'assistant',
          content,
          agent: 'quote_agent',
          quote: swiftQuote,
          toolsUsed: ['calculate_premium'],
        }}
      />,
    )
    expect(screen.queryByText('Rs 99,999')).not.toBeInTheDocument()
    expect(screen.getByText('₹18,757')).toBeInTheDocument()
    expect(screen.getByText('Quote Agent')).toBeInTheDocument()
    expect(screen.getByText('calculate_premium')).toBeInTheDocument()
  })

  it('renders markdown tables when there is no card', () => {
    const content = '| Part | Cost |\n|---|---|\n| Bumper | Rs 5,000 |'
    render(
      <MessageBubble message={{ id: '2', role: 'assistant', content, agent: 'policy_qa_agent' }} />,
    )
    expect(screen.getByRole('table')).toHaveTextContent('Rs 5,000')
  })
})
