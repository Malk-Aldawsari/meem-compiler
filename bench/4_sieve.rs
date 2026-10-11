fn main() {
    let limit: usize = std::hint::black_box(20000000);
    let mut composite = vec![false; limit + 1];
    let mut a = 2;
    while a * a <= limit {
        if !composite[a] { let mut b = a * a; while b <= limit { composite[b] = true; b += a; } }
        a += 1;
    }
    let mut primes = 0u64;
    for i in 2..=limit { if !composite[i] { primes += 1; } }
    println!("{}", primes);
}
