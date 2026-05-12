import { useEffect, useRef, useCallback } from 'react'

interface SSEOptions {
  onMessage: (event: string, data: unknown) => void
  onError?: (error: Event) => void
  enabled?: boolean
}

export function useSSE(url: string, options: SSEOptions) {
  const { onMessage, onError, enabled = true } = options
  const eventSourceRef = useRef<EventSource | null>(null)
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout>>()
  const reconnectAttempt = useRef(0)
  const maxReconnectDelay = 30_000

  const connect = useCallback(() => {
    if (!enabled) return

    try {
      const es = new EventSource(url)
      eventSourceRef.current = es

      es.onopen = () => {
        reconnectAttempt.current = 0
      }

      es.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          onMessage(event.type || 'message', data)
        } catch {
          onMessage(event.type || 'message', event.data)
        }
      }

      es.onerror = (error) => {
        es.close()
        onError?.(error)

        // Exponential backoff
        const delay = Math.min(
          1000 * 2 ** reconnectAttempt.current,
          maxReconnectDelay
        )
        reconnectAttempt.current += 1

        reconnectTimeoutRef.current = setTimeout(() => {
          connect()
        }, delay)
      }
    } catch {
      // Connection failed, retry with backoff
      const delay = Math.min(
        1000 * 2 ** reconnectAttempt.current,
        maxReconnectDelay
      )
      reconnectAttempt.current += 1

      reconnectTimeoutRef.current = setTimeout(() => {
        connect()
      }, delay)
    }
  }, [url, onMessage, onError, enabled])

  useEffect(() => {
    connect()
    return () => {
      eventSourceRef.current?.close()
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current)
      }
    }
  }, [connect])
}
