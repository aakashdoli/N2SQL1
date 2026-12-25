using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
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
/// Spins up the real ASP.NET Core pipeline in memory with a fake Python backend.
/// </summary>
public class TestApiFactory : WebApplicationFactory<Program>
{
    private readonly FakePythonHandler _handler;
    private readonly long? _maxFileSizeBytes;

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
}
