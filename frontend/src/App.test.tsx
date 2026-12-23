import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from './App'
import { chatResponse, swiftQuote } from './test/fixtures'

function mockFetch(...responses: Array<{ status?: number; body: unknown }>) {
  const fn = vi.fn()
  for (const r of responses) {
    fn.mockResolvedValueOnce(
      // A 204 response must have no body (as the real /api/feedback sends).
      new Response(r.status === 204 ? null : JSON.stringify(r.body), {
        status: r.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
  }
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('App', () => {
  it('sends a message, shows the reply with agent badge and quote card, keeps the thread', async () => {
    const fetch = mockFetch(
      {
        body: chatResponse({
          reply: 'Here are your plans.',
          agent: 'quote_agent',
          intent: 'quote',
          tools_used: ['vehicle_lookup', 'calculate_premium'],
          quote: swiftQuote,
        }),
      },
      { body: chatResponse({ reply: 'Happy to help.' }) },
    )
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'Quote for my Swift{Enter}')

    expect(await screen.findByText('Here are your plans.')).toBeInTheDocument()
    expect(screen.getByText('₹18,757')).toBeInTheDocument()
    expect(screen.getAllByText('Quote Agent').length).toBeGreaterThan(0)
    expect(screen.getByText('vehicle_lookup')).toBeInTheDocument()

    const firstBody = fetch.mock.calls[0][1].body as FormData
    expect(firstBody.get('message')).toBe('Quote for my Swift')
    expect(firstBody.get('thread_id')).toBeNull()

    await user.type(screen.getByLabelText('Message'), 'thanks{Enter}')
    await screen.findByText('Happy to help.')
    const secondBody = fetch.mock.calls[1][1].body as FormData
    expect(secondBody.get('thread_id')).toBe('thread-abc12345')
  })

  it('works over plain HTTP, where crypto.randomUUID is not available', async () => {
    vi.stubGlobal('crypto', { ...globalThis.crypto, randomUUID: undefined })
    mockFetch({ body: chatResponse({ reply: 'Here are your plans.' }) })
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'Quote for my Swift{Enter}')

    expect(await screen.findByText('Quote for my Swift')).toBeInTheDocument()
    expect(await screen.findByText('Here are your plans.')).toBeInTheDocument()
  })

  it('shows the API error message and reference when rate limited', async () => {
    mockFetch({
      status: 429,
      body: {
        error: { code: 'rate_limited', message: 'Too many messages.', request_id: 'req-429-abc' },
      },
    })
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByText('What is NCB and how does it work?'))

    expect(await screen.findByRole('alert')).toHaveTextContent('Too many messages.')
    expect(screen.getByRole('alert')).toHaveTextContent('req-429-abc')
  })

  it('uploads a photo with the message', async () => {
    const fetch = mockFetch({
      body: chatResponse({ reply: 'Please share your policy number.', agent: 'claims_agent' }),
    })
    const user = userEvent.setup()
    render(<App />)

    const photo = new File(['jpeg-bytes'], 'dent.jpg', { type: 'image/jpeg' })
    await user.upload(screen.getByTestId('file-input'), photo)
    expect(screen.getByAltText('Selected damage photo')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /send/i }))

    await screen.findByText('Please share your policy number.')
    const body = fetch.mock.calls[0][1].body as FormData
    expect((body.get('image') as File).name).toBe('dent.jpg')
  })

  it('rejects unsupported files before uploading', async () => {
    const fetch = mockFetch()
    const user = userEvent.setup({ applyAccept: false })
    render(<App />)

    await user.upload(
      screen.getByTestId('file-input'),
      new File(['gif'], 'a.gif', { type: 'image/gif' }),
    )

    expect(await screen.findByRole('alert')).toHaveTextContent('JPEG, PNG or WebP')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('new chat clears messages and resets the thread on the server', async () => {
    const fetch = mockFetch(
      { body: chatResponse({ reply: 'First reply' }) },
      { body: { cleared_thread_id: 'thread-abc12345', thread_id: 'thread-new99999' } },
    )
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'hi{Enter}')
    await screen.findByText('First reply')
    await user.click(screen.getByRole('button', { name: /new chat/i }))

    await waitFor(() => expect(screen.queryByText('First reply')).not.toBeInTheDocument())
    expect(fetch.mock.calls[1][0]).toBe('/api/reset')
    await waitFor(() =>
      expect(localStorage.getItem('autoshield.thread_id')).toBe('thread-new99999'),
    )
  })

  it('sends thumbs-up feedback for a traced reply and locks the buttons', async () => {
    const fetch = mockFetch(
      { body: chatResponse({ reply: 'NCB is a discount.', run_id: 'run-123' }) },
      { status: 204, body: null },
    )
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'What is NCB?{Enter}')
    await screen.findByText('NCB is a discount.')
    await user.click(screen.getByRole('button', { name: 'Helpful' }))

    expect(await screen.findByText('Thanks for the feedback')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Helpful' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Not helpful' })).toBeDisabled()
    const [url, init] = fetch.mock.calls[1]
    expect(url).toBe('/api/feedback')
    expect(JSON.parse(init.body as string)).toEqual({ run_id: 'run-123', score: 1 })
  })

  it('hides feedback buttons when the reply has no trace id', async () => {
    mockFetch({ body: chatResponse({ reply: 'Hello there.' }) })
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'hi{Enter}')
    await screen.findByText('Hello there.')
    expect(screen.queryByRole('button', { name: 'Helpful' })).not.toBeInTheDocument()
  })

  it('undoes the rating and shows the error when feedback fails', async () => {
    mockFetch(
      { body: chatResponse({ reply: 'NCB is a discount.', run_id: 'run-456' }) },
      {
        status: 502,
        body: {
          error: { code: 'feedback_failed', message: 'Could not save your feedback. Try again.' },
        },
      },
    )
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Message'), 'What is NCB?{Enter}')
    await screen.findByText('NCB is a discount.')
    await user.click(screen.getByRole('button', { name: 'Not helpful' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not save your feedback.')
    expect(screen.getByRole('button', { name: 'Not helpful' })).toBeEnabled()
    expect(screen.queryByText('Thanks for the feedback')).not.toBeInTheDocument()
  })
})
