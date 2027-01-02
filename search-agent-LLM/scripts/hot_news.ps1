# Run one HOT NEWS round: Claude searches the web and saves a digest to PostgreSQL.
# Keep this file ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without BOM.
Set-Location (Join-Path $PSScriptRoot '..')
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = $OutputEncoding
# Use the signed-in Claude account, not an API key
$env:ANTHROPIC_API_KEY = $null

$tools = 'WebSearch,mcp__hot-news__get_recent_topics,mcp__hot-news__add_articles,mcp__hot-news__save_hot_topics'
Get-Content -Raw -Encoding UTF8 'prompts\hot_news_agent_v1.md' |
    claude -p --model sonnet --strict-mcp-config --mcp-config 'config\mcp_hot_news.json' --tools WebSearch --allowedTools $tools
exit $LASTEXITCODE
