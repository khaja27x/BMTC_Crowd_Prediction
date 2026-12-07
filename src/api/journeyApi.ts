import type {
  JourneyIntelligenceRequest,
  JourneyIntelligenceResponse,
  RouteCatalogResponse,
  CrowdPredictionResponse,
} from '../types/journey'

const RAW_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '')

export class JourneyApiError extends Error {
  readonly status?: number
  readonly kind: 'network' | 'timeout' | 'http'

  constructor(
    message: string,
    kind: 'network' | 'timeout' | 'http',
    status?: number,
  ) {
    super(message)
    this.name = 'JourneyApiError'
    this.kind = kind
    this.status = status
  }
}

export async function searchJourneyIntelligence(
  payload: JourneyIntelligenceRequest,
  options?: { signal?: AbortSignal; timeoutMs?: number },
): Promise<JourneyIntelligenceResponse> {
  const timeoutMs = options?.timeoutMs ?? 20000
  const controller = new AbortController()
  let timedOut = false

  const timeoutId = window.setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  const onExternalAbort = () => controller.abort()
  options?.signal?.addEventListener('abort', onExternalAbort, { once: true })

  try {
    const response = await fetch(`${API_BASE_URL}/api/journey/intelligence`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    })

    if (!response.ok) {
      let detail = `Request failed with status ${response.status}.`
      try {
        const errJson = (await response.json()) as { detail?: unknown }
        if (typeof errJson.detail === 'string' && errJson.detail.trim()) {
          detail = errJson.detail
        } else if (Array.isArray(errJson.detail) && errJson.detail.length > 0) {
          detail = errJson.detail
            .map((d) =>
              typeof d === 'object' && d !== null && 'msg' in d
                ? String((d as { msg: unknown }).msg)
                : String(d),
            )
            .join('; ')
        }
      } catch {
        // Ignore JSON parse error on non-JSON error responses
      }

      if (response.status === 504) {
        throw new JourneyApiError(detail, 'timeout', 504)
      }
      throw new JourneyApiError(detail, 'http', response.status)
    }

    return (await response.json()) as JourneyIntelligenceResponse
  } catch (err) {
    if (err instanceof JourneyApiError) {
      throw err
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      if (timedOut) {
        throw new JourneyApiError(
          'Journey search timed out. Please try again or narrow the search modes.',
          'timeout',
        )
      }
      throw new JourneyApiError('Request was cancelled.', 'network')
    }
    throw new JourneyApiError(
      'Backend service is unavailable. Make sure the FastAPI server is running and reachable.',
      'network',
    )
  } finally {
    window.clearTimeout(timeoutId)
    options?.signal?.removeEventListener('abort', onExternalAbort)
  }
}

export async function fetchRoutesCatalog(params: {
  q?: string
  limit?: number
  offset?: number
  signal?: AbortSignal
}): Promise<RouteCatalogResponse> {
  const searchParams = new URLSearchParams()
  if (params.q && params.q.trim()) {
    searchParams.set('q', params.q.trim())
  }
  searchParams.set('limit', String(params.limit ?? 24))
  searchParams.set('offset', String(params.offset ?? 0))

  try {
    const response = await fetch(
      `${API_BASE_URL}/api/routes?${searchParams.toString()}`,
      {
        method: 'GET',
        signal: params.signal,
      },
    )
    if (!response.ok) {
      throw new JourneyApiError(
        `Failed to load BMTC routes (HTTP ${response.status}).`,
        'http',
        response.status,
      )
    }
    return (await response.json()) as RouteCatalogResponse
  } catch (err) {
    if (err instanceof JourneyApiError) {
      throw err
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new JourneyApiError('Route catalog request was cancelled.', 'network')
    }
    throw new JourneyApiError(
      'Backend service is unavailable. Make sure the FastAPI server is running and reachable.',
      'network',
    )
  }
}

export async function fetchRouteCrowdEstimate(
  routeId: string,
  departureTime: string,
  day: string,
): Promise<CrowdPredictionResponse> {
  const searchParams = new URLSearchParams({ departure_time: departureTime, day })
  try {
    const response = await fetch(
      `${API_BASE_URL}/api/routes/${encodeURIComponent(routeId)}/crowd?${searchParams.toString()}`,
    )
    if (!response.ok) {
      throw new JourneyApiError(
        `Unable to estimate crowd for this route (HTTP ${response.status}).`,
        'http',
        response.status,
      )
    }
    return (await response.json()) as CrowdPredictionResponse
  } catch (err) {
    if (err instanceof JourneyApiError) throw err
    throw new JourneyApiError(
      'Could not load this route’s crowd estimate. Check that the backend is running.',
      'network',
    )
  }
}
