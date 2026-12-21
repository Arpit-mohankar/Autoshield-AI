import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface Props {
  children: string
  /** When a structured card shows the same figures, hide the LLM's markdown tables. */
  hideTables?: boolean
}

export function Markdown({ children, hideTables }: Props) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table: ({ children: rows }) =>
            hideTables ? null : (
              <div className="table-wrap">
                <table>{rows}</table>
              </div>
            ),
          a: ({ href, children: text }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {text}
            </a>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}
