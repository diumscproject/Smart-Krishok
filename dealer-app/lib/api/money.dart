/// Money as an exact count of paisa (1/100 taka).
///
/// The backend serialises every amount as a string with two decimals, such as
/// `"1350.00"`. Parsing that into a `double` would introduce rounding error, so
/// this app never does: amounts are parsed straight into integer paisa, added
/// and multiplied as integers, and formatted back for display.
class Money implements Comparable<Money> {
  const Money.fromPaisa(this.paisa);

  static const Money zero = Money.fromPaisa(0);

  final int paisa;

  /// Parses `"1350.00"`, `"1350.5"`, `"1350"`, `"-20.00"`.
  /// Throws [FormatException] for anything else, including more than two
  /// decimals, which would mean silently dropping money.
  factory Money.parse(String text) {
    final s = text.trim();
    final m = RegExp(r'^(-)?(\d+)(?:\.(\d{1,2}))?$').firstMatch(s);
    if (m == null) {
      throw FormatException('Not a money amount', text);
    }
    final negative = m.group(1) != null;
    final whole = int.parse(m.group(2)!);
    final frac = (m.group(3) ?? '').padRight(2, '0');
    final value = whole * 100 + int.parse(frac);
    return Money.fromPaisa(negative ? -value : value);
  }

  /// Like [parse] but tolerates a missing value.
  static Money? tryParse(Object? value) {
    if (value == null) return null;
    try {
      return Money.parse(value.toString());
    } on FormatException {
      return null;
    }
  }

  Money operator +(Money other) => Money.fromPaisa(paisa + other.paisa);
  Money operator -(Money other) => Money.fromPaisa(paisa - other.paisa);
  Money operator *(int quantity) => Money.fromPaisa(paisa * quantity);

  bool get isZero => paisa == 0;

  /// The wire format: `"1350.00"`.
  String toApiString() {
    final sign = paisa < 0 ? '-' : '';
    final abs = paisa.abs();
    return '$sign${abs ~/ 100}.${(abs % 100).toString().padLeft(2, '0')}';
  }

  /// Display format with thousands separators: `Tk 1,350.00`.
  String format() {
    final sign = paisa < 0 ? '-' : '';
    final abs = paisa.abs();
    final whole = (abs ~/ 100).toString();
    final buf = StringBuffer();
    for (var i = 0; i < whole.length; i++) {
      if (i > 0 && (whole.length - i) % 3 == 0) buf.write(',');
      buf.write(whole[i]);
    }
    return '${sign}Tk ${buf.toString()}.${(abs % 100).toString().padLeft(2, '0')}';
  }

  @override
  int compareTo(Money other) => paisa.compareTo(other.paisa);

  @override
  bool operator ==(Object other) => other is Money && other.paisa == paisa;

  @override
  int get hashCode => paisa.hashCode;

  @override
  String toString() => toApiString();
}
