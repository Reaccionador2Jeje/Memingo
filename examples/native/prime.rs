// Same deliberately simple algorithm and range as prime.mgo.
fn prime(n: i64) -> bool {
    if n < 2 {
        return false;
    }
    let mut divisor: i64 = 2;
    while divisor * divisor <= n {
        if n % divisor == 0 {
            return false;
        }
        divisor += 1;
    }
    true
}

fn main() {
    let mut n: i64 = 2;
    let mut count: i64 = 0;
    while n <= 100_000 {
        if prime(n) {
            count += 1;
        }
        n += 1;
    }
    println!("{count}");
}
