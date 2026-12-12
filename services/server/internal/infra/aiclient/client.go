// Package aiclient cung cấp HTTP client gọi Backend FastAPI (POST /api/retrieval).
package aiclient

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/url"
	"time"
)

// RetrievalResult là payload result trả về từ Backend AI.
// type RetrievalResult struct {
// 	Input              string         `json:"input"`
// 	ExtractedHierarchy map[string]any `json:"extracted_hierarchy"`
// 	NodeInformation    map[string]any `json:"node_information"`
// 	RelatedDocuments   []any          `json:"related_documents"`
// 	RelatedNodes       []any          `json:"related_nodes"`
// 	Relationships      []any          `json:"relationships"`
// }
type RetrievalResult struct {
	Input              string         `json:"input"`
	RelevantLaws       []any          `json:"relevant_laws"`
	RelevantDocuments  []any          `json:"relevant_documents"`
}

type retrievalRequest struct {
	Input string `json:"input"`
}

type retrievalEnvelope struct {
	Success    bool            `json:"success"`
	StatusCode int             `json:"status_code"`
	Message    string          `json:"message"`
	Result     json.RawMessage `json:"result"`
	Errors     []string        `json:"errors"`
}

// Client là HTTP client gọi Backend FastAPI.
type Client struct {
	baseURL    string
	httpClient *http.Client
}

// NewClient tạo client mới với base URL và timeout cho trước.
func NewClient(baseURL string, timeoutSeconds int) *Client {
	return &Client{
		baseURL: baseURL,
		httpClient: &http.Client{
			Timeout: time.Duration(timeoutSeconds) * time.Second,
		},
	}
}

// Retrieve gửi câu hỏi pháp lý sang Backend FastAPI và trả về kết quả cấu trúc.
func (c *Client) Retrieve(ctx context.Context, input string) (*RetrievalResult, error) {
	url, err := url.Parse(fmt.Sprintf("%s/api/v1/retrieval/hybrid-graph", c.baseURL))

	if err != nil {
		slog.Error("parse URL that bai", "URL", c.baseURL, "error", err)
		return nil, fmt.Errorf("parse URL thất bại: %w", err)
	}

	q := url.Query()
	q.Set("input", input)
	url.RawQuery = q.Encode()

	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url.String(), nil)

	if err != nil {
		return nil, fmt.Errorf("tạo HTTP request thất bại: %w", err)
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		slog.Error("gọi Backend AI that bai", "URL", url.String(), "error", err)
		return nil, fmt.Errorf("gọi Backend AI thất bại: %w", err)
	}
	defer resp.Body.Close()

	respBody, err := io.ReadAll(resp.Body)
	if err != nil {
		slog.Error("đọc response body that bai", "response", resp, "error", err)
		return nil, fmt.Errorf("đọc response body thất bại: %w", err)
	}

	var env retrievalEnvelope
	if err := json.Unmarshal(respBody, &env); err != nil {
		slog.Error("parse response JSON that bai", "response", string(respBody), "error", err)
		return nil, fmt.Errorf("parse response JSON thất bại: %w (raw: %s)", err, string(respBody))
	}

	if !env.Success || resp.StatusCode < 200 || resp.StatusCode >= 300 {
		slog.Error("Backend AI trả lỗi", "status", resp.StatusCode, "message", env.Message, "errors", env.Errors)
		return nil, fmt.Errorf("backend AI trả lỗi (status %d): %s", env.StatusCode, env.Message)
	}

	var result RetrievalResult
	if err := json.Unmarshal(env.Result, &result); err != nil {
		return nil, fmt.Errorf("parse field 'result' thất bại: %w", err)
	}

	return &result, nil
}
