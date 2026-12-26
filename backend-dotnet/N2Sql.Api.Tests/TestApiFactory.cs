using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using N2Sql.Api.Services;

namespace N2Sql.Api.Tests;

/// <summary>
/// Fake HTTP handler standing in for the Python FastAPI service so tests never hit the network or an AI key.
/// </summary>
public class FakePythonHandler : HttpMessageHandler
{
    private readonly Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> _responder;

    public List<HttpRequestMessage> ReceivedRequests { get; } = [];

    public FakePythonHandler(
        Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> responder)
    {
        _responder = responder;
    }

    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request,
        CancellationToken cancellationToken)
    {
        ReceivedRequests.Add(request);
        return _responder(request, cancellationToken);
    }
}

/// <summary>
/// Spins up the real ASP.NET Core pipeline in memory with a fake Python backend
/// and a fresh temporary SQLite database per test.
/// </summary>
public class TestApiFactory : WebApplicationFactory<Program>
{
    private readonly FakePythonHandler _handler;
    private readonly long? _maxFileSizeBytes;
    private readonly string _dbPath = Path.Combine(
        Path.GetTempPath(),
        $"n2sql-test-{Guid.NewGuid():N}.db");

    public TestApiFactory(FakePythonHandler handler, long? maxFileSizeBytes = null)
    {
        _handler = handler;
        _maxFileSizeBytes = maxFileSizeBytes;
    }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.ConfigureAppConfiguration((_, config) =>
        {
            var overrides = new Dictionary<string, string?>
            {
                ["ConnectionStrings:HistoryDb"] = $"Data Source={_dbPath}",
                ["PythonApi:BaseUrl"] = "http://fake-python.local",
                ["PythonApi:TimeoutSeconds"] = "5",
                ["Cors:AllowedOrigins:0"] = "http://localhost:4200"
            };
            if (_maxFileSizeBytes.HasValue)
            {
                overrides["Uploads:MaxFileSizeBytes"] = _maxFileSizeBytes.Value.ToString();
            }
            config.AddInMemoryCollection(overrides);
        });

        builder.ConfigureServices(services =>
        {
            services.AddHttpClient<PythonAiClient>()
                .ConfigurePrimaryHttpMessageHandler(() => _handler);
        });
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        if (!disposing)
        {
            return;
        }

        SqliteConnection.ClearAllPools();
        TryDelete(_dbPath);
        TryDelete(_dbPath + "-shm");
        TryDelete(_dbPath + "-wal");
    }

    private static void TryDelete(string path)
    {
        try
        {
            if (File.Exists(path))
            {
                File.Delete(path);
            }
        }
        catch (IOException)
        {
            // Ignore cleanup lock races in temp directory
        }
    }
}
