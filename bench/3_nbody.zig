const std = @import("std");

var x = [5]f64{ 0.0, 4.84143144246472090, 8.34336671824457987, 12.8943695621391310, 15.3796971148509165 };
var y = [5]f64{ 0.0, -1.16032004402742839, 4.12479856412430479, -15.1111514016986312, -25.9193146099879641 };
var z = [5]f64{ 0.0, -0.103622044471123109, -0.403523417114321381, -0.223307578892655734, 0.179258772950371181 };
var vx = [5]f64{ 0.0, 0.606326392995832020, -1.01077434617879236, 1.08279100644153536, 0.979090732243897976 };
var vy = [5]f64{ 0.0, 2.81198684491626016, 1.82566237123041186, 0.868713018169608219, 0.594698998647676060 };
var vz = [5]f64{ 0.0, -0.0252183616598876288, 0.00841576137658415351, -0.0108326374013636358, -0.0347559555040781037 };
var m = [5]f64{ 39.4784176043574320, 0.0376936748703894930, 0.0112863261319687660, 0.00172372405705971007, 0.00203368686992463042 };

fn energy() f64 {
    var e: f64 = 0.0;
    for (0..5) |a| {
        e += 0.5 * m[a] * (vx[a] * vx[a] + vy[a] * vy[a] + vz[a] * vz[a]);
        var b: usize = a + 1;
        while (b < 5) : (b += 1) {
            const dx = x[a] - x[b];
            const dy = y[a] - y[b];
            const dz = z[a] - z[b];
            e -= m[a] * m[b] / @sqrt(dx * dx + dy * dy + dz * dz);
        }
    }
    return e;
}

pub fn main() !void {
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d:.9}\n", .{energy()});
    const dt: f64 = 0.01;
    var step: i64 = 0;
    while (step < 2000000) : (step += 1) {
        for (0..5) |a| {
            var b: usize = a + 1;
            while (b < 5) : (b += 1) {
                const dx = x[a] - x[b];
                const dy = y[a] - y[b];
                const dz = z[a] - z[b];
                const d2 = dx * dx + dy * dy + dz * dz;
                const mag = dt / (d2 * @sqrt(d2));
                vx[a] -= dx * m[b] * mag;
                vy[a] -= dy * m[b] * mag;
                vz[a] -= dz * m[b] * mag;
                vx[b] += dx * m[a] * mag;
                vy[b] += dy * m[a] * mag;
                vz[b] += dz * m[a] * mag;
            }
        }
        for (0..5) |a| {
            x[a] += dt * vx[a];
            y[a] += dt * vy[a];
            z[a] += dt * vz[a];
        }
    }
    try stdout.print("{d:.9}\n", .{energy()});
}
