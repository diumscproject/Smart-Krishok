import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'messages_screen.dart';

/// Weather alerts: threshold rules over a live forecast API (not a trained model), for the
/// farmer's zone. The same alerts go out by SMS so feature-phone farmers get them too.
class WeatherScreen extends StatefulWidget {
  const WeatherScreen({super.key});

  @override
  State<WeatherScreen> createState() => _WeatherScreenState();
}

class _WeatherScreenState extends State<WeatherScreen> {
  String? _scenario;
  Key _key = UniqueKey();

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final zone = app.farmer?.zone;
    return Scaffold(
      appBar: AppBar(title: const Text('Weather alerts')),
      body: Column(children: [
        if (app.demoMode)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: DropdownButtonFormField<String?>(
              initialValue: _scenario,
              decoration: const InputDecoration(labelText: 'Demo scenario'),
              items: const [
                DropdownMenuItem(value: null, child: Text('Live forecast')),
                DropdownMenuItem(value: 'storm', child: Text('Storm')),
                DropdownMenuItem(value: 'heavy_rain', child: Text('Heavy rain')),
                DropdownMenuItem(value: 'heatwave', child: Text('Heatwave')),
                DropdownMenuItem(value: 'mixed', child: Text('Mixed')),
                DropdownMenuItem(value: 'calm', child: Text('Calm')),
              ],
              onChanged: (v) => setState(() {
                _scenario = v;
                _key = UniqueKey();
              }),
            ),
          ),
        Expanded(
          child: Loader<(WeatherReport?, Object?, List<AppNotification>)>(
            key: _key,
            load: () async {
              WeatherReport? report;
              Object? err;
              try {
                report = await app.api.weather(
                    lat: zone?.latitude, lon: zone?.longitude, zone: zone?.name, demoScenario: _scenario);
              } on ApiException catch (e) {
                err = e;
              }
              List<AppNotification> sms = const [];
              try {
                sms = (await app.api.notifications()).where((n) => n.isWeather).toList();
              } on ApiException {
                // Messages are a bonus here; the forecast is the main content.
              }
              return (report, err, sms);
            },
            builder: (context, data, reload) {
              final (report, err, sms) = data;
              return ListView(padding: const EdgeInsets.all(16), children: [
                Text('Zone: ${zone?.name ?? '-'}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
                const SizedBox(height: 8),
                if (err != null) ErrorPanel(error: err, onRetry: reload),
                if (report != null && report.status != 'ok')
                  Text(
                      report.status == 'stale'
                          ? 'Showing the last forecast we have (live forecast not reachable).'
                          : 'The forecast service is not available right now.',
                      style: const TextStyle(color: warnOrange, fontSize: 16)),
                if (report != null && report.alerts.isEmpty && report.status != 'unavailable')
                  const Card(
                    child: ListTile(
                      leading: Icon(Icons.wb_sunny, color: krishokGreen, size: 36),
                      title: Text('No weather warnings for the next days', style: TextStyle(fontSize: 18)),
                    ),
                  ),
                if (report != null)
                  for (final a in report.alerts) _AlertCard(a),
                if (sms.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  const Text('Alerts sent to you by SMS', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                  for (final n in sms) NotificationTile(n),
                ],
                const SizedBox(height: 12),
                const Text('Alerts are rules over a live weather forecast (rain, heat, storm thresholds).',
                    style: TextStyle(fontSize: 14, color: Colors.black54)),
              ]);
            },
          ),
        ),
      ]),
    );
  }
}

class _AlertCard extends StatelessWidget {
  const _AlertCard(this.a);
  final WeatherAlert a;

  @override
  Widget build(BuildContext context) {
    final color = switch (a.severity) { 'severe' => rejectRed, 'warning' => warnOrange, _ => Colors.amber.shade800 };
    final icon = switch (a.type) { 'rain' => Icons.water_drop, 'heat' => Icons.thermostat, 'storm' => Icons.thunderstorm, _ => Icons.warning };
    return Card(
      shape: RoundedRectangleBorder(side: BorderSide(color: color, width: 2), borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icon, color: color, size: 40),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${a.severity.toUpperCase()} · ${a.date}', style: TextStyle(color: color, fontWeight: FontWeight.bold)),
              const SizedBox(height: 4),
              Text(a.messageEn, style: const TextStyle(fontSize: 18)),
              if (a.messageBn != null) Text(a.messageBn!, style: const TextStyle(fontSize: 17)),
              if (a.adviceEn != null) ...[
                const SizedBox(height: 4),
                Text(a.adviceEn!, style: const TextStyle(fontSize: 15, color: Colors.black54)),
              ],
            ]),
          ),
        ]),
      ),
    );
  }
}
