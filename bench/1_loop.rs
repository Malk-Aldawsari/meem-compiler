fn main() {
    let mut sum: i64 = 0;
    let n: i64 = std::hint::black_box(300000000);
    for i in 0..n { sum += i % 7 * 3 + i % 3; }
    println!("{}", sum);
}
